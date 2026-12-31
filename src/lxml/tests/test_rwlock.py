import threading
import time
import unittest
from contextlib import contextmanager
from functools import partial, wraps

from lxml.tests._testlock import _RWLock as RWLock, trace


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

    @assert_perf_counters(read_acquired=3, write_acquired=1)
    def test_try_lock_read(self, lock):
        self.assertTrue(lock.try_lock_read())
        self.assertEqual(1, lock.reader_count)
        self.assertTrue(lock.try_lock_read())
        self.assertEqual(2, lock.reader_count)
        lock.unlock_read()
        lock.unlock_read()
        self.assertEqual(0, lock.reader_count)

        # The owner of the write lock can read.
        lock.lock_write()
        self.assertTrue(lock.try_lock_read())
        lock.unlock_read()
        lock.unlock_write()
        self.assertEqual(0, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)

    def test_try_lock_read_while_writing(self):
        lock = RWLock()
        locked = threading.Event()
        release = threading.Event()

        def write():
            lock.lock_write()
            locked.set()
            release.wait()
            lock.unlock_write()

        with self.run_threads(write):
            locked.wait()
            self.assertFalse(lock.try_lock_read())
            self.assertEqual(0, lock.reader_count)
            release.set()

        self.assertTrue(lock.try_lock_read())
        lock.unlock_read()
        self.assertEqual(0, lock.reader_count)

    def test_try_lock_read_while_writer_waits(self):
        lock = RWLock()
        lock.lock_read()

        def write():
            lock.lock_write()
            lock.unlock_write()

        with self.run_threads(write):
            while not lock.writer_blocking_readers:
                pass  # until the writer has claimed the lock and waits for our read lock
            self.assertFalse(lock.try_lock_read())
            lock.unlock_read()

        self.assertEqual(0, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)

    def test_pending_items_processed_by_writer(self):
        lock = RWLock()
        log = lock.watch_pending_items()
        locked = threading.Event()
        release = threading.Event()

        def write():
            lock.lock_write()
            locked.set()
            release.wait()
            lock.lock_write()
            lock.unlock_write()
            log.append("inner unlock")
            lock.unlock_write()

        with self.run_threads(write):
            locked.wait()
            lock.add_pending_item("a")
            lock.add_pending_item("b")
            release.set()

        # Processed before the writer releases the lock, released after that.
        self.assertEqual(
            ["inner unlock", ("processed", ["a", "b"], True), ("released", ["a", "b"], False)],
            log)

    def test_pending_items_processed_by_last_reader(self):
        lock = RWLock()
        log = lock.watch_pending_items()
        reading = threading.Event()
        release = threading.Event()

        def read():
            lock.lock_read()
            reading.set()
            release.wait()
            lock.unlock_read()

        with self.run_threads(read):
            reading.wait()
            lock.lock_read()
            lock.add_pending_item("a")
            lock.unlock_read()
            # Left to the reader that is still reading.
            self.assertEqual([], log)
            release.set()

        # Processed with the write lock, released after that.
        self.assertEqual([("processed", ["a"], True), ("released", ["a"], False)], log)
        self.assertEqual(0, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)

    def test_pending_items_processed_if_lock_free(self):
        lock = RWLock()
        log = lock.watch_pending_items()
        lock.add_pending_item("a")
        lock.process_pending_items()
        self.assertEqual([("processed", ["a"], True), ("released", ["a"], False)], log)
        self.assertEqual(0, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)

        # Not while another thread reads: it processes them when it releases the lock.
        del log[:]
        reading = threading.Event()
        release = threading.Event()

        def read():
            lock.lock_read()
            reading.set()
            release.wait()
            lock.unlock_read()

        with self.run_threads(read):
            reading.wait()
            lock.add_pending_item("b")
            lock.process_pending_items()
            self.assertEqual([], log)
            release.set()

        self.assertEqual([("processed", ["b"], True), ("released", ["b"], False)], log)

    @assert_perf_counters(read_acquired=3, write_acquired=1)
    def test_try_upgrade_read_lock(self, lock):
        lock.lock_read()
        self.assertTrue(lock.try_upgrade_read_lock())
        self.assertTrue(lock.writer_blocking_readers)
        self.assertEqual(threading.get_ident(), lock.lock_thread_id)
        lock.unlock_write()
        # The read lock is gone, too.
        self.assertEqual(0, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)

        # Not if there are other readers.
        lock.lock_read()
        lock.lock_read()
        self.assertFalse(lock.try_upgrade_read_lock())
        self.assertEqual(2, lock.reader_count)
        self.assertFalse(lock.writer_blocking_readers)
        lock.unlock_read()
        lock.unlock_read()
        self.assertEqual(0, lock.reader_count)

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
