# cython: freethreading_compatible=True
# distutils: define_macros=LXML_LOCK_PERFORMANCE=1

cimport cython

cimport cpython.pythread as python
cimport cpython.ref

from contextlib import contextmanager

include "../rwlock.pxi"


cdef class _RWLock:
    cdef RWLock _lock

    def __cinit__(self):
        self._lock = RWLock()

    @property
    def reader_count(self):
        return atomic_load(&self._lock._reader_count) & (2**30 - 1)

    @property
    def writer_blocking_readers(self) -> bool:
        return atomic_load(&self._lock._reader_count) < 0

    @property
    def writer_reentry(self):
        return self._lock._writer_reentry

    @property
    def lock_thread_id(self):
        return load_relaxed(&self._lock._write_locked_id) - 1

    def get_perf_counters(self):
        return self._lock.get_perf_counters()

    @property
    def writers_waiting_for_writer(self):
        # A performance counter that writers increment before they wait for another writer.
        return atomic_load(&self._lock._perf_counters.write_wait_on_writer)

    @contextmanager
    def read_lock(self):
        self.lock_read()
        try:
            yield
        finally:
            self.unlock_read()

    @contextmanager
    def write_lock(self):
        self.lock_write()
        try:
            yield
        finally:
            self.unlock_write()

    def lock_read(self):
        self._lock.lock_read()

    def try_lock_read(self) -> bool:
        return self._lock.try_lock_read()

    def try_upgrade_read_lock(self) -> bool:
        return self._lock.try_upgrade_read_lock()

    def add_pending_item(self, item):
        """Leave an object to the next thread that holds the write lock.
        """
        cpython.ref.Py_INCREF(item)
        if self._lock._add_pending_item(<void*> item) < 0:
            cpython.ref.Py_DECREF(item)
            raise MemoryError()

    def process_pending_items(self):
        """Process the pending items with the write lock if it is free.
        """
        self._lock._process_pending_items_if_free()

    def watch_pending_items(self) -> list:
        """Start logging the pending items that this lock processes and releases,
        with the lock state at that time.  Returns the (new) log.
        """
        global _watched_lock, _pending_items_log
        _watched_lock = self._lock
        _pending_items_log = []
        return _pending_items_log

    def unlock_read(self):
        self._lock.unlock_read()

    def lock_write(self):
        self._lock.lock_write()

    def unlock_write(self):
        self._lock.unlock_write()

    def lock_write_with(self, _RWLock second_lock):
        """Lock two locks for writing at the same time.
        """
        if self._lock is second_lock._lock:
            self._lock.lock_write()
        else:
            self._lock.lock_write_with(second_lock._lock)

    def unlock_write_with(self, _RWLock second_lock):
        """Unlock two locks for writing after locking them at the same time.
        """
        if self._lock is second_lock._lock:
            self._lock.unlock_write()
        else:
            self._lock.unlock_write_with(second_lock._lock)


cdef RWLock _watched_lock = None
cdef list _pending_items_log = None


cdef int _log_items(str action, void** items, Py_ssize_t count) except -1:
    if _pending_items_log is not None:
        _pending_items_log.append((
            action, [<object> items[i] for i in range(count)],
            atomic_load(&_watched_lock._reader_count) < 0))
    return 0


# The lock calls these without a way to report an exception, so they log what they can:
# a missing entry fails the test that watches the lock, and the items still get released.

cdef void _log_processed_items(void** items, Py_ssize_t count) noexcept:
    try:
        _log_items("processed", items, count)
    except:
        pass


cdef void _log_released_items(void** items, Py_ssize_t count) noexcept:
    try:
        _log_items("released", items, count)
    except:
        pass
    for i in range(count):
        cpython.ref.Py_DECREF(<object> items[i])
    cpython.mem.PyMem_Free(items)


_process_pending_items = _log_processed_items
_release_pending_items = _log_released_items


def trace(test_function):
    """Compiled test trace helper.
    """
    import sys
    from functools import partial, wraps
    from threading import get_ident as get_thread_id

    _print = sys.stdout.write
    sysmon = sys.monitoring
    tool_id = sysmon.DEBUGGER_ID

    print_lock: cython.pymutex

    test_function_startline = test_function.__code__.co_firstlineno

    def trace_event(event, code, instruction_offset, *arg):
        filename: str = code.co_filename
        if 'test_' in filename and code.co_firstlineno < test_function_startline:
            return sysmon.DISABLE
        if 'lock' not in filename and 'etree' not in filename:
            return sysmon.DISABLE

        message = f"[{get_thread_id() & 0xffffffff:08x}] {event:6} {code.co_name}\n"
        with print_lock:
            _print(message)

    @wraps(test_function)
    def method(*args):
        sysmon.use_tool_id(tool_id, "tracer")
        sysmon.set_events(tool_id, sysmon.events.PY_START | sysmon.events.PY_RETURN)

        sysmon.register_callback(
            tool_id, sysmon.events.PY_START, partial(trace_event, 'call'))
        sysmon.register_callback(
            tool_id, sysmon.events.PY_RETURN, partial(trace_event, 'return'))

        test_function(*args)

        sysmon.clear_tool_id(tool_id)

    return method
