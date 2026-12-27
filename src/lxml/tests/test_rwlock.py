import threading
import time
import unittest
from contextlib import contextmanager
from functools import partial, wraps

from lxml.tests._testlock import _RWLock as RWLock, handoff_without_gil, trace


def diff_perf_counters(start_counters, end_counters):
    return {
        name: end_value - start_counters[name]
        for name, end_value in end_counters.items()
    }


def assert_perf_counters(**counter_diffs):
    def decorator(f):
        @wraps(f)
        def check_counters(self):
            lock = RWLock()
            start_counters = lock.get_perf_counters()

            f(self, lock)

            end_counters = lock.get_perf_counters()
            diff = diff_perf_counters(start_counters, end_counters)

            for name in counter_diffs:
                assert name in diff, f"Test bug: unknown counter name '{name}'"

            differences = []
            for name, diff_value in diff.items():
                if name in counter_diffs:
                    expected_diff_value = counter_diffs[name]
                    if expected_diff_value is None:
                        continue
                else:
                    expected_diff_value = 0

                if diff_value != expected_diff_value:
                    differences.append(f"{name} == {diff_value} != {expected_diff_value}")

            if differences:
                self.fail(', '.join(sorted(differences)))

        return check_counters
    return decorator


class RWLockTest(unittest.TestCase):
    @contextmanager
    def run_threads(self, *functions):

        def name(target, _counter={}):
            if isinstance(target, partial):
                target = target.func
            try:
                count = _counter[target]
            except KeyError:
                count = 1
            _counter[target] = count + 1
            return f"{target.__name__}-{count:02d}"

        threads = [threading.Thread(target=function, name=name(function)) for function in functions]
        for thread in threads:
            thread.start()
        yield
        for thread in threads:
            thread.join()

    @assert_perf_counters(read_acquired=2)
    def test_lock_read(self, lock):
        assert lock.reader_count == 0, lock.reader_count
        lock.lock_read()
        assert lock.reader_count == 1, lock.reader_count
        lock.unlock_read()
        assert lock.reader_count == 0, lock.reader_count
        lock.lock_read()
        assert lock.reader_count == 1, lock.reader_count
        lock.unlock_read()
        assert lock.reader_count == 0, lock.reader_count

    @assert_perf_counters(read_acquired=4)
    def test_lock_read_reentry(self, lock):
        lock.lock_read()
        assert lock.reader_count == 1, lock.reader_count

        lock.lock_read()
        assert lock.reader_count == 2, lock.reader_count
        lock.unlock_read()
        assert lock.reader_count == 1, lock.reader_count
        lock.lock_read()
        assert lock.reader_count == 2, lock.reader_count
        lock.unlock_read()
        assert lock.reader_count == 1, lock.reader_count

        lock.unlock_read()
        assert lock.reader_count == 0, lock.reader_count

        lock.lock_read()
        assert lock.reader_count == 1, lock.reader_count
        lock.unlock_read()
        assert lock.reader_count == 0, lock.reader_count

    @assert_perf_counters(write_acquired=3)
    def test_lock_write(self, lock):
        assert not lock.writer_blocking_readers
        assert lock.reader_count == 0, lock.reader_count
        lock.lock_write()
        assert lock.writer_blocking_readers
        assert lock.reader_count == 0, lock.reader_count
        lock.unlock_write()
        assert not lock.writer_blocking_readers
        assert lock.reader_count == 0, lock.reader_count

        lock.lock_write()
        assert lock.reader_count == 0, lock.reader_count
        lock.unlock_write()
        assert lock.reader_count == 0, lock.reader_count

        lock.lock_write()
        assert lock.reader_count == 0, lock.reader_count
        lock.unlock_write()
        assert lock.reader_count == 0, lock.reader_count

    @assert_perf_counters(write_acquired=2, write_reentry=3)
    def test_lock_write_reentry(self, lock):
        assert not lock.writer_blocking_readers
        assert lock.writer_reentry == 0, lock.writer_reentry
        lock.lock_write()
        assert lock.writer_blocking_readers
        assert lock.reader_count == 0, lock.reader_count
        assert lock.writer_reentry == 0, lock.writer_reentry

        lock.lock_write()
        assert lock.writer_blocking_readers
        assert lock.writer_reentry == 1, lock.writer_reentry
        lock.unlock_write()
        assert lock.writer_blocking_readers
        assert lock.writer_reentry == 0, lock.writer_reentry

        lock.lock_write()
        assert lock.writer_reentry == 1, lock.writer_reentry
        lock.unlock_write()
        assert lock.writer_reentry == 0, lock.writer_reentry

        lock.lock_write()
        assert lock.writer_reentry == 1, lock.writer_reentry
        lock.unlock_write()
        assert lock.writer_blocking_readers
        assert lock.writer_reentry == 0, lock.writer_reentry

        lock.unlock_write()
        assert not lock.writer_blocking_readers
        assert lock.writer_reentry == 0, lock.writer_reentry

        lock.lock_write()
        assert lock.writer_reentry == 0, lock.writer_reentry
        lock.unlock_write()
        assert lock.writer_reentry == 0, lock.writer_reentry

    @assert_perf_counters(write_acquired=2, write_wait_on_writer=1)
    def test_lock_write_wait_writers(self, lock):
        order = []

        start = threading.Barrier(2)
        release = threading.Event()

        def thread_lock():
            order.append("locking (1)")
            lock.lock_write()
            assert lock.writer_blocking_readers
            order.append("locked (1)")

            start.wait()
            order.append("waiting")

            release.wait()

            order.append("releasing (1)")
            lock.unlock_write()
            order.append("released (1)")

        def thread_wait():
            start.wait()
            order.append("waiting")

            lock.lock_write()
            order.append("locked (2)")
            lock.unlock_write()
            order.append("released (2)")

        with self.run_threads(thread_lock, thread_wait):
            # Release the first writer only when the second one waits for it.  (An event that
            # the second writer sets before calling lock_write() can let the first one release
            # the lock before, and then the second writer does not wait.)
            while not lock.writers_waiting_for_writer:
                pass
            release.set()

        self.assertListEqual(['locking (1)', 'locked (1)', 'waiting', 'waiting', 'releasing (1)'], order[:5])
        self.assertListEqual(['locked (2)', 'released (1)', 'released (2)'], sorted(order[5:]))

    def test_lock_write_wait_readers(self):
        lock = RWLock()

        order = []
        reader_ids = range(1, 10)

        start = threading.Barrier(len(reader_ids) + 1)
        waiting = threading.Barrier(len(reader_ids) + 1 + 1)
        release = threading.Event()

        def thread_lock_read(n):
            order.append(f"locking ({n})")
            lock.lock_read()
            order.append(f"locked ({n})")
            assert not lock.writer_blocking_readers

            start.wait()
            order.append(f"waiting ({n})")

            waiting.wait()

            assert "locked (write)" not in order

            order.append(f"releasing ({n})")
            lock.unlock_read()
            order.append(f"released ({n})")

        def thread_wait_write():
            start.wait()
            order.append(f"waiting (write)")

            waiting.wait()

            lock.lock_write()
            assert lock.writer_blocking_readers
            release.wait()
            order.append(f"locked (write)")
            assert lock.writer_blocking_readers
            lock.unlock_write()
            order.append(f"released (write)")

        readers = [partial(thread_lock_read, n) for n in reader_ids]

        with self.run_threads(thread_wait_write, *readers):
            waiting.wait()
            release.set()

        self.assertListEqual(
            [f'locked ({n})' for n in reader_ids] + [f'locking ({n})' for n in reader_ids] + [f'waiting ({n})' for n in reader_ids] + ["waiting (write)"],
            sorted(order[:3*len(reader_ids) + 1]))

        #self.assertListEqual(['locking (1)', 'locked (1)', 'waiting (2)', 'waiting (1)', 'releasing (1)'], order[:5])
        #self.assertListEqual(['locked (2)', 'released (1)', 'released (2)'], sorted(order[5:]))

    @assert_perf_counters(write_acquired=2, read_wait_on_writer=4, read_acquired=4, write_wait_on_reader=None)
    def test_lock_write_hand_off_to_waiting_readers(self, lock):
        # The readers that wait for a writer get the lock before the next writer.
        order = []
        reader_ids = range(1, 5)

        def thread_lock_read(n):
            lock.lock_read()
            order.append(f"read ({n})")
            lock.unlock_read()

        lock.lock_write()
        with self.run_threads(*[partial(thread_lock_read, n) for n in reader_ids]):
            while lock.reader_count < len(reader_ids):
                pass
            order.append("write (1)")
            if handoff_without_gil:
                readers_passed = lock.unlock_write_and_wait_for_readers()
            else:
                lock.unlock_write()
                readers_passed = True
            lock.lock_write()
            order.append("write (2)")
            lock.unlock_write()

        # With the GIL, they pass the hand-off from the writer without the GIL, so that the next
        # writer can wait for that without releasing the GIL.
        self.assertTrue(readers_passed)
        self.assertListEqual(["write (1)"], order[:1])
        self.assertListEqual([f"read ({n})" for n in reader_ids], sorted(order[1:-1]))
        self.assertListEqual(["write (2)"], order[-1:])

    def test_concurrent_read_write_processing(self):
        lock = RWLock()

        memory = bytearray(range(50))
        failures = []

        def read():
            for i, ch in enumerate(memory, memory[0]):
                if ch != i:
                    failures.append(f"{ch} != {i}")

        def write():
            for i, ch in enumerate(memory):
                memory[i] = ch + 1

        def reader():
            start.wait()
            with lock.read_lock():
                read()

        def writer():
            start.wait()
            with lock.write_lock():
                write()

        def writereader():
            start.wait()
            with lock.write_lock():
                write()
                with lock.read_lock():
                    read()

        """
        # Deadlocks! - would require remembering what threads own the read lock to allow upgrading to a write lock.
        def reader_writer():
            start.wait()
            with lock.read_lock():
                read()
                with lock.write_lock():
                    write()
        """

        threads = [reader, writer, writereader] * 33
        start = threading.Barrier(len(threads))

        with self.run_threads(*threads):
            pass

        n_writers = len(threads) - threads.count(reader)
        self.assertEqual(memory, bytearray(range(n_writers, n_writers + len(memory))))

        self.assertFalse(failures)

    def test_concurrent_read_write_locking(self):
        lock = RWLock()
        guard_lock = threading.Lock()

        # Thread monitoring:

        local = threading.local()

        reader_count = 0
        writer_count = 0

        def lock_read():
            nonlocal reader_count
            lock.lock_read()
            with guard_lock:
                reader_count += 1

        def unlock_read():
            nonlocal reader_count
            with guard_lock:
                reader_count -= 1
            lock.unlock_read()

        def lock_write():
            nonlocal writer_count
            lock.lock_write()
            writer_count += 1

        def unlock_write():
            nonlocal writer_count
            writer_count -= 1
            lock.unlock_write()

        def expect(readers, writers):
            rw = (reader_count, writer_count)
            if readers >= 0:
                ok = rw == (readers, writers)
            else:
                ok = writer_count == writers and rw[0] >= - readers

            try:
                counts = local.counts
            except AttributeError:
                counts = local.counts = []
            counts.append("(ok)" if ok else {'expected': (readers, writers), 'actual': rw})

        def check():
            counts = local.counts
            self.assertListEqual(counts, ['(ok)'] * len(counts))

        # The test threads:

        def wait(t=0.1):
            time.sleep(t)

        def read():
            start.wait()

            lock_read()
            expect(-1,0)
            wait()
            expect(-1,0)
            unlock_read()

        def write():
            start.wait()

            lock_write()
            expect(0, 1)
            wait()
            expect(0, 1)
            unlock_write()

        def rw_once():
            start.wait()

            lock_write()
            expect(0, 1)
            wait()
            expect(0, 1)

            lock_read()
            expect(1, 1)
            wait()
            expect(1, 1)
            unlock_read()

            expect(0, 1)
            unlock_write()

        def rw_many():
            start.wait()

            lock_write()
            expect(0, 1)
            wait()
            expect(0, 1)

            lock_read()
            expect(1, 1)
            wait()
            expect(1, 1)

            lock_read()
            expect(2, 1)
            unlock_read()

            expect(1, 1)

            lock_read()
            expect(2, 1)
            wait()
            expect(2, 1)
            unlock_read()

            expect(1, 1)
            unlock_read()

            expect(0, 1)

            lock_read()
            expect(1, 1)
            wait()
            expect(1, 1)
            unlock_read()

            expect(0, 1)
            unlock_write()

        failures = []

        def guard(func):
            @wraps(func)
            def wrapped():
                try:
                    func()
                except Exception as exc:
                    import traceback
                    traceback.print_exc()
                    if not failures:
                        failures.append(str(exc))

                    # Try to clean up
                    while reader_count:
                        unlock_read()
                    while writer_count:
                        unlock_write()

                try:
                    check()
                except AssertionError as exc:
                    failures.append(str(exc))

            return wrapped

        threads = [
            guard(func)
            for func in (
                read,
                write,
                #rw_once,
                #rw_many,
            )
            for _ in range(2)
        ]

        start = threading.Barrier(len(threads))

        with self.run_threads(*threads):
            pass

        self.assertFalse(failures)


def test_suite():
    suite = unittest.TestSuite()
    suite.addTests([unittest.defaultTestLoader.loadTestsFromTestCase(RWLockTest)])
    return suite

if __name__ == '__main__':
    print('to test use test.py %s' % __file__)
