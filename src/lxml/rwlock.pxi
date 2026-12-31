"""Read-write lock implementation.
"""

cdef extern from * nogil:
    """
#include <pythread.h>
#include <stdint.h>

#ifndef LXML_ATOMICS_ENABLED
    #define LXML_ATOMICS_ENABLED 1
#endif

#ifndef LXML_LOCK_PERFORMANCE
    #define LXML_LOCK_PERFORMANCE 0
#endif

#define __lxml_atomic_int_type int32_t
#define __lxml_nonatomic_int_type int32_t

/* For standard C atomics, get the headers first so we have ATOMIC_INT_LOCK_FREE */
/* defined when we decide to use them. */
#if LXML_ATOMICS_ENABLED && (defined(__STDC_VERSION__) && \
                        (__STDC_VERSION__ >= 201112L) && \
                        !defined(__STDC_NO_ATOMICS__))
    #include <stdatomic.h>
#endif

#if LXML_ATOMICS_ENABLED && defined(Py_ATOMIC_H)
    /* "Python.h" included "pyatomics.h" */

    #define __lxml_atomic_compare_exchange(value, expected, desired)  _Py_atomic_compare_exchange_int32((value), (expected), (desired))
    #define __lxml_atomic_add(value, arg)     _Py_atomic_add_int32((value), (arg))
    #define __lxml_atomic_incr(value)  __lxml_atomic_add((value),  1)
    #define __lxml_atomic_decr(value)  __lxml_atomic_add((value), -1)
    #define __lxml_atomic_load(value)  _Py_atomic_load_int32((value))

    #if defined(LXML_DEBUG_ATOMICS) && defined(_MSC_VER)
        #pragma message ("Using pyatomics.h atomics")
    #elif defined(LXML_DEBUG_ATOMICS)
        #warning "Using pyatomics.h atomics"
    #endif

#elif LXML_ATOMICS_ENABLED && (defined(__STDC_VERSION__) && \
                        (__STDC_VERSION__ >= 201112L) && \
                        !defined(__STDC_NO_ATOMICS__) && \
                       ATOMIC_INT_LOCK_FREE == 2)
    /* C11 atomics are available and ATOMIC_INT_LOCK_FREE is definitely on */
    #undef __lxml_atomic_int_type
    #define __lxml_atomic_int_type _Atomic __lxml_nonatomic_int_type

    #define __lxml_atomic_compare_exchange(value, expected, desired)  atomic_compare_exchange_strong((value), (expected), (desired))
    #define __lxml_atomic_add(value, arg)     atomic_fetch_add_explicit((value), (arg), memory_order_seq_cst)
    #define __lxml_atomic_incr(value)  __lxml_atomic_add((value),  1)
    #define __lxml_atomic_decr(value)  __lxml_atomic_add((value), -1)
    #define __lxml_atomic_load(value)  atomic_load((value))

    #if defined(LXML_DEBUG_ATOMICS) && defined(_MSC_VER)
        #pragma message ("Using standard C11 atomics")
    #elif defined(LXML_DEBUG_ATOMICS)
        #warning "Using standard C11 atomics"
    #endif

#elif LXML_ATOMICS_ENABLED && (__GNUC__ >= 5 || (__GNUC__ == 4 && \
                    (__GNUC_MINOR__ > 1 ||  \
                    (__GNUC_MINOR__ == 1 && __GNUC_PATCHLEVEL__ >= 2))))

    /* gcc >= 4.1.2 */
    #define __lxml_atomic_add(value, arg)     __sync_fetch_and_add((value), (arg))
    #define __lxml_atomic_incr(value)  __sync_fetch_and_add((value), 1)
    #define __lxml_atomic_decr(value)  __sync_fetch_and_sub((value), 1)
    #define __lxml_atomic_load(value)  __sync_fetch_and_add((value), 0)

    static int __lxml_atomic_compare_exchange(__lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value = __sync_val_compare_and_swap(value, *expected, desired);
        if (old_value != *expected) {
            *expected = old_value;
            return 0;
        }
        return 1;
    }

    #ifdef LXML_DEBUG_ATOMICS
        #warning "Using GNU atomics"
    #endif

#elif LXML_ATOMICS_ENABLED && defined(_MSC_VER)
    /* msvc */
    #include <intrin.h>

    #pragma intrinsic (_InterlockedExchangeAdd, _InterlockedCompareExchange)

    #define __lxml_atomic_add(value, arg) _InterlockedExchangeAdd((value), (arg))
    #define __lxml_atomic_incr(value)  __lxml_atomic_add((value),  1)
    #define __lxml_atomic_decr(value)  __lxml_atomic_add((value), -1)
    #define __lxml_atomic_load(value)  (*(value))

    static int __lxml_atomic_compare_exchange(__lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value = (__lxml_nonatomic_int_type) _InterlockedCompareExchange(
            (volatile long *) value, (long) desired, (long) *expected);
        if (old_value != *expected) {
            *expected = old_value;
            return 0;
        }
        return 1;
    }

    #ifdef LXML_DEBUG_ATOMICS
        #pragma message ("Using MSVC atomics")
    #endif

#elif PY_VERSION_HEX >= 0x030d0000
    /* Python critical section */
    #undef LXML_ATOMICS_ENABLED
    #define LXML_ATOMICS_ENABLED 0

    static __lxml_nonatomic_int_type __lxml_atomic_add_cs(PyObject *cs, __lxml_atomic_int_type *value, __lxml_nonatomic_int_type arg) {
        __lxml_nonatomic_int_type old_value;
        Py_BEGIN_CRITICAL_SECTION(cs);
        old_value = *value;
        *value = old_value + arg;
        Py_END_CRITICAL_SECTION();
        return old_value;
    }

    #define __lxml_atomic_add(value, arg)   __lxml_atomic_add_cs(__pyx_v_self, value, arg)
    #define __lxml_atomic_incr(value)  __lxml_atomic_add((value),  1)
    #define __lxml_atomic_decr(value)  __lxml_atomic_add((value), -1)
    #define __lxml_atomic_load(value)  (*(value))

    static int __lxml_atomic_compare_exchange_cs(PyObject *cs, __lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value;
        int retval;
        Py_BEGIN_CRITICAL_SECTION(cs);
        old_value = *value;
        if (old_value == *expected) {
            *value = desired;
            retval = 1;
        } else {
            *expected = old_value;
            retval = 0;
        }
        Py_END_CRITICAL_SECTION();
        return retval;
    }

    #define __lxml_atomic_compare_exchange(value, expected, desired)  __lxml_atomic_compare_exchange_cs(__pyx_v_self, (value), (expected), (desired))

    #if defined(LXML_DEBUG_ATOMICS) && defined(_MSC_VER)
        #pragma message ("Not using atomics, using CPython critical section")
    #elif defined(LXML_DEBUG_ATOMICS)
        #warning "Not using atomics, using CPython critical section"
    #endif

#else
    #undef LXML_ATOMICS_ENABLED
    #define LXML_ATOMICS_ENABLED 0

    #define __lxml_atomic_add(value, arg)      ((*(value)) += (arg), (*(value) - (arg)))
    #define __lxml_atomic_incr(value)  (*(value))++
    #define __lxml_atomic_decr(value)  (*(value))--
    #define __lxml_atomic_load(value)  (*(value))

    static int __lxml_atomic_compare_exchange(__lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value = *value;
        if (old_value == *expected) {
            *value = desired;
            return 1;
        } else {
            *expected = old_value;
            return 0;
        }
    }

    #if defined(LXML_DEBUG_ATOMICS) && defined(_MSC_VER)
        #pragma message ("Not using atomics, using the GIL")
    #elif defined(LXML_DEBUG_ATOMICS)
        #warning "Not using atomics, using the GIL"
    #endif
#endif

/* Re-entrant read locks need to know which read locks a thread holds.  The read locks of
   a thread that reads alone (the "first reader") are counted in the RWLock itself, which
   only needs a cheap thread id.  Other readers record theirs in a thread-local stack.  */

/* Unique per running thread and cheap: the thread pointer where it is known to be one. */
#if defined(__linux__) && (defined(__x86_64__) || defined(__aarch64__) || defined(__i386__)) && defined(__has_builtin)
    #if __has_builtin(__builtin_thread_pointer)
        #define __LXML_THREAD_ID_FROM_POINTER 1
    #endif
#endif
#if defined(__LXML_THREAD_ID_FROM_POINTER)
    #define __lxml_thread_id()  ((uintptr_t) __builtin_thread_pointer())
#elif defined(_MSC_VER) && defined(_M_X64)
    #include <intrin.h>
    #define __lxml_thread_id()  ((uintptr_t) __readgsqword(0x30))
#elif defined(_MSC_VER) && defined(_M_IX86)
    #include <intrin.h>
    #define __lxml_thread_id()  ((uintptr_t) __readfsdword(0x18))
#else
    #define __lxml_thread_id()  ((uintptr_t) PyThread_get_thread_ident() + 1)
#endif

/* The thread ids of the first reader and of the write lock owner are read by other threads. */
#if defined(__GNUC__) || defined(__clang__)
    #define __lxml_load_relaxed(ptr)  __atomic_load_n((ptr), __ATOMIC_RELAXED)
    #define __lxml_store_relaxed(ptr, value)  __atomic_store_n((ptr), (value), __ATOMIC_RELAXED)
#else
    #define __lxml_load_relaxed(ptr)  (*(volatile uintptr_t *) (ptr))
    #define __lxml_store_relaxed(ptr, value)  (*(volatile uintptr_t *) (ptr) = (value))
#endif

#ifndef LXML_THREAD_LOCAL
    #if defined(_MSC_VER)
        #define LXML_THREAD_LOCAL __declspec(thread)
    #elif defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
        #define LXML_THREAD_LOCAL _Thread_local
    #else
        #define LXML_THREAD_LOCAL __thread
    #endif
#endif

/* The thread-local stack of read locks, as tagged RWLock pointers.  Read locks beyond
   __LXML_MAX_READ_HOLDS are counted but not recorded. */
#define __LXML_MAX_READ_HOLDS 16
/* A nested read lock that does not count as reader (the thread holds the lock already). */
#define __LXML_READ_HOLD_NESTED ((uintptr_t) 1)
typedef struct {
    Py_ssize_t count;
    uintptr_t holds[__LXML_MAX_READ_HOLDS];
} __lxml_read_holds;

static LXML_THREAD_LOCAL __lxml_read_holds __lxml_thread_read_holds;
#define __lxml_get_read_holds()  (&__lxml_thread_read_holds)

#if LXML_LOCK_PERFORMANCE
    #define __lxml_inc_counter(counter)  __lxml_atomic_incr((counter))
    typedef struct {
        __lxml_atomic_int_type read_acquired;
        __lxml_atomic_int_type write_acquired;
        __lxml_atomic_int_type write_reentry;
        __lxml_atomic_int_type read_wait_on_writer;
        __lxml_atomic_int_type write_wait_on_reader;
        __lxml_atomic_int_type write_wait_on_writer;
        __lxml_atomic_int_type write_wait_on_upgrade;
        __lxml_atomic_int_type write_upgrade;
        __lxml_atomic_int_type write_upgrade_conflict;
        __lxml_atomic_int_type update_acquired;
        __lxml_atomic_int_type write_wait_on_update;
    } __lxml_lock_perf;
#else
    /* Fake counter struct that just provides all attributes. */
    #define __lxml_inc_counter(counter)
    typedef struct {
        unsigned int read_acquired: 1;
        unsigned int write_acquired: 1;
        unsigned int write_reentry: 1;
        unsigned int read_wait_on_writer: 1;
        unsigned int write_wait_on_reader: 1;
        unsigned int write_wait_on_writer: 1;
        unsigned int write_wait_on_upgrade: 1;
        unsigned int write_upgrade: 1;
        unsigned int write_upgrade_conflict: 1;
        unsigned int update_acquired: 1;
        unsigned int write_wait_on_update: 1;
    } __lxml_lock_perf;
#endif
    """
    const bint ATOMICS_ENABLED "LXML_ATOMICS_ENABLED"
    ctypedef long atomic_int "__lxml_atomic_int_type"
    ctypedef long nonatomic_int "__lxml_nonatomic_int_type"

    nonatomic_int atomic_add  "__lxml_atomic_add"   (atomic_int *value, nonatomic_int arg) noexcept
    nonatomic_int atomic_incr "__lxml_atomic_incr"  (atomic_int *value) noexcept
    nonatomic_int atomic_decr "__lxml_atomic_decr"  (atomic_int *value) noexcept
    nonatomic_int atomic_load "__lxml_atomic_load"  (atomic_int *value) noexcept
    int atomic_compare_exchange "__lxml_atomic_compare_exchange"  (atomic_int *value, nonatomic_int *expected, nonatomic_int desired) noexcept

    ctypedef size_t thread_id "uintptr_t"
    thread_id current_thread_id "__lxml_thread_id" () noexcept
    thread_id load_relaxed "__lxml_load_relaxed" (thread_id *value) noexcept
    void store_relaxed "__lxml_store_relaxed" (thread_id *value, thread_id new_value) noexcept

    ctypedef struct read_holds "__lxml_read_holds":
        Py_ssize_t count
        thread_id* holds
    read_holds* get_read_holds "__lxml_get_read_holds" () noexcept
    const Py_ssize_t MAX_READ_HOLDS "__LXML_MAX_READ_HOLDS"
    const thread_id READ_HOLD_NESTED "__LXML_READ_HOLD_NESTED"

    const bint COUNT_LOCK_PERFORMANCE "LXML_LOCK_PERFORMANCE"
    void inc_perf_counter "__lxml_inc_counter" (atomic_int *counter)

    ctypedef struct lock_perf "__lxml_lock_perf":
        atomic_int read_acquired
        atomic_int write_acquired
        atomic_int write_reentry
        atomic_int read_wait_on_writer
        atomic_int write_wait_on_reader
        atomic_int write_wait_on_writer
        atomic_int write_wait_on_upgrade
        atomic_int write_upgrade
        atomic_int write_upgrade_conflict
        atomic_int update_acquired
        atomic_int write_wait_on_update

cdef extern from *:
    """
#if defined(PYPY_VERSION) && !defined(_WIN32)
#include <time.h>
#endif

/* Let other threads take the GIL while this one spins, e.g. readers that need it to continue. */
static void __lxml_yield_gil(void) {
    Py_BEGIN_ALLOW_THREADS
#if defined(PYPY_VERSION) && !defined(_WIN32)
    {
        /* PyPy does not wake up the threads that wait for the GIL when it is released (except on
           Windows), they look at it every 0.1 ms, so keep it free for that long. */
        struct timespec pause = {0, 100000};
        nanosleep(&pause, NULL);
    }
#endif
    Py_END_ALLOW_THREADS
}
    """
    void yield_gil "__lxml_yield_gil" () noexcept


cdef extern from *:
    """
    /* See RWLock._spin_while_locked().  With the GIL, spinning does not help. */
    #ifndef LXML_LOCK_SPIN_COUNT
        #ifdef Py_GIL_DISABLED
            #define LXML_LOCK_SPIN_COUNT 1000
        #else
            #define LXML_LOCK_SPIN_COUNT 0
        #endif
    #endif
    """
    const int LOCK_SPIN_COUNT "LXML_LOCK_SPIN_COUNT"

cdef const nonatomic_int max_lock_reader_count = 1 << 30

# States of the upgrade of a read lock to the write lock (RWLock._upgrade_state).
cdef enum:
    UPGRADE_NONE = 0
    # a thread claimed (or is about to claim) the lock for its upgrade, or holds the update lock
    UPGRADE_ACTIVE = 1
    UPGRADE_ENDING = 2  # the upgrading thread is releasing the claim
    UPGRADE_WANTED = 4  # added to the state while a thread waits for the update lock


@cython.final
@cython.internal
@cython.profile(False)
@cython.linetrace(False)
cdef class RWLock:
    """Writer-preferring Read-Write lock.

    Uses atomics to avoid locking in the non-congested case.
    Uses 'PyMutex' to block readers and writers while writing.

    Read locks are re-entrant: a thread that holds the read lock takes it again without
    waiting for a waiting writer.

    A thread that holds the read lock can take the write lock without releasing its read
    lock ("upgrade"), so that no other thread modifies what it is reading in between.  Since
    only one thread can do that at a time, lock_write() raises RuntimeError if another thread
    already waits for the read lock of this thread to write (see _upgrade()).

    The update lock is a read lock that reserves the upgrade for its owner: it excludes
    writers and other update locks, but not readers.  Its owner takes the write lock without
    such conflicts and returns to the update lock when it releases the write lock, also
    temporarily (see downgrade_update()).
    """
    cdef thread_id _write_locked_id
    # The fast paths of lock_read() and unlock_read() only write the next three fields.  They
    # follow the object header (16 or 32 bytes), the vtable pointer and _write_locked_id, so they
    # fill one 16-byte aligned block and thus one cache line of the (16-byte aligned) object.
    # Otherwise, concurrent readers move two cache lines back and forth.
    cdef atomic_int _reader_count
    # The read locks of the "first reader", which took the read lock while no other thread
    # held it, are tracked here.  Other threads record theirs in a thread-local stack.
    cdef int _first_reader_holds   # counted read locks
    cdef thread_id _first_reader
    cdef int _first_reader_nested  # nested read locks that do not count as readers
    cdef atomic_int _readers_departing
    cdef atomic_int _readers_waiting
    cdef cython.pymutex _readers_wait_lock
    cdef cython.pymutex _readers_wait_guard
    cdef cython.pymutex _writer_wait_lock
    cdef cython.pymutex _writer_lock
    cdef int _writer_reentry
    # The upgrade of read locks to the write lock: one thread at a time, while writers wait.
    cdef atomic_int _upgrade_state
    cdef cython.pymutex _upgrade_lock    # held by the upgrading thread, writers wait for it
    cdef int _upgraded_holds            # (write lock owner) its read locks when it upgraded
    cdef int _upgraded_released         # (write lock owner) of those, released while writing
    cdef int _owner_unrecorded_reads    # (write lock owner) nested read locks beyond MAX_READ_HOLDS
    # The owner of the update lock (read by other threads), which holds '_writer_lock' and
    # the upgrade state UPGRADE_ACTIVE besides a read lock that it does not record as reader
    # (see _counted_read_holds()).
    cdef thread_id _update_owner
    cdef int _update_reentry
    cdef int _write_locked_updates      # (write lock owner) taken by lock_update() instead
    cdef lock_perf _perf_counters

    @cython.inline
    @cython.profile(False)
    cdef unsigned long _my_lock_id(self) noexcept:
        # "+1" to make sure that "== 0" really means "no thread waiting".
        return python.PyThread_get_thread_ident() + 1

    @cython.inline
    @cython.profile(False)
    cdef bint _owns_write_lock(self, unsigned long lock_id) noexcept nogil:
        return lock_id == load_relaxed(&self._write_locked_id)

    def get_perf_counters(self) -> dict:
        """Return the current performance counters as dict.
        """
        if COUNT_LOCK_PERFORMANCE:
            return self._perf_counters
        else:
            return {}

    # Read locking.

    cdef void _unblock_readers(self, nonatomic_int waiting_readers) noexcept:
        while atomic_load(&self._readers_waiting) == 0:
            # Wait for the first reader to acquire the lock.
            yield_gil()

        # Signal to the reader that we noticed it taking the lock.
        waiting_already = atomic_add(&self._readers_waiting, waiting_readers)
        assert waiting_already == -1, waiting_already

        # Unlock the first reader.
        self._readers_wait_lock.release()

    cdef void _wait_for_pending_readers_to_start(self) noexcept:
        """Wait for any pending readers to start running after a writer unblocked them."""
        while atomic_load(&self._readers_waiting) > 0:
            yield_gil()

    cdef void _spin_while_locked(self, cython.pymutex* mutex) noexcept:
        """Spin a little while another thread holds the mutex, before acquiring it.

        In the hand-offs between readers and writers, the other thread usually releases
        the mutex soon.  Free-threaded CPython's PyMutex spins before it blocks, too, but
        does not see the mutex being released while it spins (CPython gh-162421), so that
        each hand-off would take the whole spin.
        """
        for _ in range(LOCK_SPIN_COUNT):
            if not mutex[0].locked():
                break
            with nogil:
                pass

    cdef void _wait_to_read(self) noexcept:
        # Guard against concurrent readers.
        self._spin_while_locked(&self._readers_wait_guard)
        with self._readers_wait_guard:
            inc_perf_counter(&self._perf_counters.read_wait_on_writer)

            # Wait for writer to unblock us.
            with self._readers_wait_lock:
                # Signal the writer that we have acquired the lock.
                readers_waiting = atomic_decr(&self._readers_waiting)

                if readers_waiting == 0:
                    # We acquired the lock first and notified the writer about it.
                    # Wait for the writer to release the lock to us.
                    self._spin_while_locked(&self._readers_wait_lock)
                    self._readers_wait_lock.acquire()

            inc_perf_counter(&self._perf_counters.read_acquired)

    cdef void lock_read(self) noexcept:
        cdef thread_id me = current_thread_id()
        readers_before = atomic_incr(&self._reader_count)
        if readers_before >= 0:
            # Only readers active => go!
            inc_perf_counter(&self._perf_counters.read_acquired)
            if readers_before == 0:
                # The only reader.
                self._first_reader_holds = 1
                store_relaxed(&self._first_reader, me)
            elif load_relaxed(&self._first_reader) == me:
                self._first_reader_holds += 1
            else:
                self._record_read_lock(0)
            return
        self._lock_read_writer_waiting(me)

    @cython.final
    cdef void _lock_read_writer_waiting(self, thread_id me) noexcept:
        cdef read_holds* holds
        if self._owns_write_lock(self._my_lock_id()):
            # I own the write lock => ignore the read lock and read!
            atomic_decr(&self._reader_count)
            inc_perf_counter(&self._perf_counters.read_acquired)
            if load_relaxed(&self._first_reader) == me:
                # (The read lock of this thread was upgraded.)
                self._first_reader_nested += 1
                return
            holds = get_read_holds()
            if holds.count >= MAX_READ_HOLDS:
                self._owner_unrecorded_reads += 1
            self._record_read_lock(READ_HOLD_NESTED)
            return

        if load_relaxed(&self._first_reader) == me:
            # The waiting writer waits for my read lock => ignore the read lock and read!
            atomic_decr(&self._reader_count)
            inc_perf_counter(&self._perf_counters.read_acquired)
            self._first_reader_nested += 1
            return

        holds = get_read_holds()
        if holds.count < MAX_READ_HOLDS and self._holds_read_lock(holds):
            # Same, but recorded in the thread-local stack.
            atomic_decr(&self._reader_count)
            inc_perf_counter(&self._perf_counters.read_acquired)
            holds.holds[holds.count] = <thread_id> <void*> self | READ_HOLD_NESTED
            holds.count += 1
            return

        # A writer is waiting => wait for lock to become free.
        self._wait_to_read()
        self._record_read_lock(0)

    cdef void unlock_read(self) noexcept:
        cdef thread_id me = current_thread_id()
        if load_relaxed(&self._first_reader) == me:
            if self._first_reader_nested:
                self._first_reader_nested -= 1
                return
            self._first_reader_holds -= 1
            if self._first_reader_holds == 0:
                store_relaxed(&self._first_reader, 0)
        elif self._forget_read_lock():
            # A nested read lock that does not count as reader.
            return

        readers_before = atomic_decr(&self._reader_count)
        if readers_before > 0:
            return
        self._unlock_read_writer_waiting(readers_before)

    @cython.final
    cdef void _unlock_read_writer_waiting(self, nonatomic_int readers_before) noexcept:
        assert readers_before != 0
        if readers_before >= 0:
            return

        if self._owns_write_lock(self._my_lock_id()):
            # I own the write lock and ignored the read lock => undo the read claim.
            atomic_incr(&self._reader_count)
            if self._owner_unrecorded_reads:
                # A nested read lock beyond the thread-local records.
                self._owner_unrecorded_reads -= 1
            elif self._upgraded_holds:
                # A read lock from before the upgrade: drop it when the upgrade ends.
                self._upgraded_released += 1
            return

        # A writer is waiting.
        readers_departing = atomic_decr(&self._readers_departing)
        if readers_departing == 1:
            # No more readers after us, notify the waiting writer.
            self._notify_writer()

    # Thread-local read lock records of readers that are not the first reader.

    @cython.final
    cdef void _record_read_lock(self, thread_id flags) noexcept:
        cdef read_holds* holds = get_read_holds()
        cdef Py_ssize_t i = holds.count
        holds.count = i + 1
        if i < MAX_READ_HOLDS:
            holds.holds[i] = <thread_id> <void*> self | flags

    @cython.final
    cdef bint _holds_read_lock(self, read_holds* holds) noexcept:
        """Check if this thread recorded a counted read lock of this RWLock.
        """
        cdef thread_id hold = <thread_id> <void*> self
        cdef Py_ssize_t i
        for i in range(min(holds.count, MAX_READ_HOLDS)):
            if holds.holds[i] == hold:
                return True
        return False

    @cython.final
    cdef thread_id _forget_read_lock(self) noexcept:
        """Remove the last record of a read lock of this RWLock and return its flags.
        """
        cdef read_holds* holds = get_read_holds()
        cdef thread_id hold
        cdef Py_ssize_t top = holds.count - 1, i
        if top >= MAX_READ_HOLDS or top < 0:
            # Not recorded.
            if top >= 0:
                holds.count = top
            return 0
        i = top
        while i >= 0:
            hold = holds.holds[i]
            if (hold & ~READ_HOLD_NESTED) == <thread_id> <void*> self:
                # (Read locks of different RWLocks may be released in a different order.)
                while i < top:
                    holds.holds[i] = holds.holds[i+1]
                    i += 1
                holds.count = top
                return hold & READ_HOLD_NESTED
            i -= 1
        # Not recorded (acquired beyond MAX_READ_HOLDS, but released in a different order),
        # which leaves the count too large: holds beyond it are not recorded either.
        return 0

    # Write locking.

    @cython.inline
    cdef void _notify_writer(self) noexcept:
        self._writer_wait_lock.release()

    cdef void _wait_for_readers_to_finish(self, nonatomic_int readers) noexcept:
        self._writer_wait_lock.acquire()

        inc_perf_counter(&self._perf_counters.write_wait_on_reader)

        # Push current readers to '_readers_departing' and wait for them to exit.
        # Note that they might have departed already, making "self._readers_departing" negative
        # before we add to it.
        readers_departing = atomic_add(&self._readers_departing, readers) + readers
        if readers_departing > 0:
            # Wait for the readers to finish.
            self._spin_while_locked(&self._writer_wait_lock)
            self._writer_wait_lock.acquire()
        self._writer_wait_lock.release()

    cdef int lock_write(self) except -1:
        """Acquire the write lock.

        Raises RuntimeError if this thread holds the read lock and another thread already
        waits for it in order to write, which the upgrade would otherwise have to let go first,
        or holds the update lock.
        """
        cdef int result = self._try_lock_write()
        if result:
            return self._raise_cannot_upgrade(result)
        return 0

    @cython.final
    cdef int _raise_cannot_upgrade(self, int result) except -1:
        if result == 1:
            raise RuntimeError(
                "Cannot lock the document for writing while this thread is reading it, "
                "because another thread is waiting to modify it.")
        raise RuntimeError(
            "Cannot lock the document for writing while this thread is reading it "
            "with more nested read locks than it keeps track of.")

    cdef void lock_write_blocking(self) noexcept:
        """Acquire the write lock without raising exceptions (for the C-API).

        Where lock_write() would raise, wait like a writer that holds no read lock, which
        waits forever for the read lock of this thread.
        """
        if self._try_lock_write():
            self._lock_write_as_writer(self._my_lock_id())

    @cython.final
    cdef int _try_lock_write(self) noexcept:
        """Acquire the write lock, or return 1 if this thread holds the read lock and cannot
        upgrade it without letting another writer go first (2 if its read locks are unknown).
        """
        my_lock_id = self._my_lock_id()

        if self._owns_write_lock(my_lock_id):
            inc_perf_counter(&self._perf_counters.write_reentry)
            self._writer_reentry += 1
            return 0

        holds = self._counted_read_holds(my_lock_id)
        if holds:
            return self._upgrade(holds, my_lock_id) if holds > 0 else 2

        self._lock_write_as_writer(my_lock_id)
        return 0

    @cython.final
    cdef int _counted_read_holds(self, unsigned long my_lock_id) noexcept:
        """Return the number of (counted) read locks that this thread holds,
        or -1 if they might exceed the thread-local records.
        """
        cdef read_holds* holds
        cdef thread_id hold
        cdef Py_ssize_t i
        # The read lock of the update lock is not recorded.
        cdef int update_hold = load_relaxed(&self._update_owner) == my_lock_id
        cdef int count = 0
        if load_relaxed(&self._first_reader) == current_thread_id():
            return update_hold + self._first_reader_holds
        if atomic_load(&self._reader_count) == 0:
            # No readers at all.
            return 0
        holds = get_read_holds()
        hold = <thread_id> <void*> self
        for i in range(min(holds.count, MAX_READ_HOLDS)):
            if holds.holds[i] == hold:
                count += 1
        if count and holds.count > MAX_READ_HOLDS:
            return -1
        return update_hold + count

    @cython.final
    cdef inline void _lock_write_as_writer(self, unsigned long my_lock_id) noexcept:
        cdef nonatomic_int readers

        if COUNT_LOCK_PERFORMANCE:
            if not self._owns_write_lock(0):
                # Risks race conditions if a writer finishes between now and us acquiring
                # the writer lock below, but that seems acceptable for a performance counter.
                inc_perf_counter(&self._perf_counters.write_wait_on_writer)
            elif load_relaxed(&self._update_owner) != 0:
                inc_perf_counter(&self._perf_counters.write_wait_on_update)

        self._writer_lock.acquire()

        while True:
            self._wait_for_pending_readers_to_start()

            readers = atomic_load(&self._reader_count)
            if readers < 0:
                # A reading thread upgrades its read lock => wait until it is done.
                inc_perf_counter(&self._perf_counters.write_wait_on_upgrade)
                self._upgrade_lock.acquire()
                self._upgrade_lock.release()
                continue

            # Claim the lock and block new readers.
            if atomic_compare_exchange(&self._reader_count, &readers, readers - max_lock_reader_count):
                break

        if readers > 0:
            self._wait_for_readers_to_finish(readers)

        # No readers, no writers => go.
        store_relaxed(&self._write_locked_id, my_lock_id)
        inc_perf_counter(&self._perf_counters.write_acquired)

    @cython.final
    cdef int _upgrade(self, int holds, unsigned long my_lock_id) noexcept:
        """Take the write lock while keeping the 'holds' read locks of this thread.

        Releasing them would let waiting writers go first, which could change or free nodes
        that the reading code of this thread still uses.  Instead, claim the lock like a
        writer (which blocks new readers and makes writers wait for the end of the upgrade),
        and wait only for the other readers.  This is impossible if another thread already
        claimed the lock (a writer, or another reading thread that upgrades), because that
        thread waits for the read lock of this one => return 1.  A thread that waits for the
        update lock goes first, since it would otherwise wait as long as others upgrade.
        """
        cdef nonatomic_int state = UPGRADE_NONE
        cdef nonatomic_int readers
        # The owner of the update lock reserved the upgrade and keeps out writers.
        cdef bint reserved = load_relaxed(&self._update_owner) == my_lock_id

        while not reserved and not atomic_compare_exchange(&self._upgrade_state, &state, UPGRADE_ACTIVE):
            if state & UPGRADE_ACTIVE:
                # Another reading thread upgrades and waits for our read lock,
                # or holds the update lock and may do so.
                inc_perf_counter(&self._perf_counters.write_upgrade_conflict)
                return 1
            # The last upgrade is ending, or a thread is about to take the update lock.
            # Neither waits for anything.
            state = UPGRADE_NONE
            yield_gil()

        self._upgrade_lock.acquire()

        while True:
            self._wait_for_pending_readers_to_start()

            readers = atomic_load(&self._reader_count)
            if readers < 0:
                # A writer claimed the lock and waits for our read lock.
                # (Not while this thread holds the update lock.)
                assert not reserved
                self._upgrade_lock.release()
                atomic_add(&self._upgrade_state, UPGRADE_NONE - UPGRADE_ACTIVE)
                inc_perf_counter(&self._perf_counters.write_upgrade_conflict)
                return 1

            # Claim the lock (our read locks are among the readers).
            if atomic_compare_exchange(&self._reader_count, &readers, readers - max_lock_reader_count):
                break

        if readers > holds:
            self._wait_for_readers_to_finish(readers - holds)

        # Only our read locks are left => go.
        self._upgraded_holds = holds
        self._upgraded_released = 0
        store_relaxed(&self._write_locked_id, my_lock_id)
        inc_perf_counter(&self._perf_counters.write_upgrade)
        inc_perf_counter(&self._perf_counters.write_acquired)
        return 0

    cdef void unlock_write(self) noexcept:
        assert self._owns_write_lock(self._my_lock_id()), f"{self._write_locked_id} != {self._my_lock_id()}"
        assert atomic_load(&self._reader_count) < 0, atomic_load(&self._reader_count)

        if self._writer_reentry > 0:
            self._writer_reentry -= 1
            return

        store_relaxed(&self._write_locked_id, 0)

        if self._upgraded_holds:
            self._end_upgrade()
            return

        readers = atomic_add(&self._reader_count, max_lock_reader_count) + max_lock_reader_count
        if readers > 0:
            self._unblock_readers(readers)

        self._writer_lock.release()

    @cython.final
    cdef void _end_upgrade(self) noexcept:
        """Release the write lock after an upgrade and keep the read locks of this thread.
        """
        cdef nonatomic_int holds = self._upgraded_holds
        cdef nonatomic_int released = self._upgraded_released
        # The owner of the update lock keeps its reservation of the upgrade.
        cdef bint reserved = load_relaxed(&self._update_owner) == self._my_lock_id()
        self._upgraded_holds = self._upgraded_released = 0

        if not reserved:
            atomic_add(&self._upgrade_state, UPGRADE_ENDING - UPGRADE_ACTIVE)

        # Lift the claim.  The read locks that this thread released while writing still count
        # => drop them now.  Wake up the readers that came in the meantime.
        readers = atomic_add(&self._reader_count, max_lock_reader_count - released) + max_lock_reader_count - holds
        if readers > 0:
            self._unblock_readers(readers)

        self._upgrade_lock.release()
        if not reserved:
            atomic_add(&self._upgrade_state, UPGRADE_NONE - UPGRADE_ENDING)

    # Update locking.

    cdef int lock_update(self) except -1:
        """Acquire the update lock, see the class docstring.

        A thread that holds the write lock takes it again instead.  A thread that already reads
        cannot wait for writers, which may wait for its read lock, and takes the write lock
        instead, which raises RuntimeError if that is impossible (see lock_write()).
        """
        cdef unsigned long my_lock_id = self._my_lock_id()
        cdef nonatomic_int state

        if load_relaxed(&self._update_owner) == my_lock_id:
            self._update_reentry += 1
            return 0
        if self._owns_write_lock(my_lock_id) or self._counted_read_holds(my_lock_id):
            self.lock_write()
            self._write_locked_updates += 1
            return 0

        # Keep out writers and other update locks.
        self._writer_lock.acquire()

        # Reserve the upgrade.  An upgrade of a reading thread that is in progress does not wait
        # for this thread, which does not read yet => keep out others and wait for it to end.
        atomic_add(&self._upgrade_state, UPGRADE_WANTED)
        state = UPGRADE_WANTED
        while not atomic_compare_exchange(&self._upgrade_state, &state, UPGRADE_ACTIVE):
            if state == UPGRADE_WANTED + UPGRADE_ACTIVE:
                self._upgrade_lock.acquire()
                self._upgrade_lock.release()
            # The upgrading thread may need the GIL, or a garbage collection may stop it.
            yield_gil()
            state = UPGRADE_WANTED

        # Nothing can claim the lock now, so the read lock does not wait.  It is not recorded
        # like other read locks, so that the upgrade always knows it (and cannot fail).
        atomic_incr(&self._reader_count)
        inc_perf_counter(&self._perf_counters.read_acquired)
        store_relaxed(&self._update_owner, my_lock_id)
        inc_perf_counter(&self._perf_counters.update_acquired)
        return 0

    cdef void unlock_update(self) noexcept:
        cdef unsigned long my_lock_id = self._my_lock_id()
        if load_relaxed(&self._update_owner) != my_lock_id:
            # lock_update() took the write lock.
            self._write_locked_updates -= 1
            self.unlock_write()
            return

        if self._update_reentry > 0:
            self._update_reentry -= 1
            return

        assert not self._owns_write_lock(my_lock_id), "update lock released while writing"
        store_relaxed(&self._update_owner, 0)
        # No writer can wait for this read lock.
        atomic_decr(&self._reader_count)
        atomic_add(&self._upgrade_state, UPGRADE_NONE - UPGRADE_ACTIVE)
        self._writer_lock.release()

    cdef int owned_update_lock_state(self) noexcept:
        """Return 0 if this thread does not own the update lock, 1 if it owns it without
        holding the write lock, 2 if it also holds the write lock.
        """
        cdef unsigned long my_lock_id = self._my_lock_id()
        if load_relaxed(&self._update_owner) != my_lock_id:
            return 0
        return 2 if self._owns_write_lock(my_lock_id) else 1

    cdef bint owns_upgraded_update_lock(self) noexcept:
        """Check if this thread owns the update lock and holds the write lock from a single
        upgrade of it, i.e. if downgrade_update() can return to the update lock.
        """
        cdef unsigned long my_lock_id = self._my_lock_id()
        return (load_relaxed(&self._update_owner) == my_lock_id and
                self._owns_write_lock(my_lock_id) and self._writer_reentry == 0 and
                self._upgraded_holds > 0)

    cdef bint is_update_locked(self) noexcept:
        """Check if a thread owns the update lock, or the write lock from lock_update().
        A reader of the lock sees the update lock that a thread took before it upgraded it
        to the write lock (which waits for readers).
        """
        return self._write_locked_updates > 0 or load_relaxed(&self._update_owner) != 0

    cdef int downgrade_update(self) noexcept:
        """Return from the write lock to the update lock (see owns_upgraded_update_lock()),
        e.g. while calling code that may wait for other readers.  Pass the result to
        upgrade_update() to take the write lock again.
        """
        # The read locks that this thread still holds after the upgrade ends.
        cdef int holds = self._upgraded_holds - self._upgraded_released
        self.unlock_write()
        return holds

    cdef void upgrade_update(self, int holds) noexcept:
        """Take the write lock again after downgrade_update(), which cannot fail since this
        thread reserved the upgrade (and the read locks of this thread are balanced).
        """
        cdef int result = self._upgrade(holds, self._my_lock_id())
        assert result == 0, result

    # Double lock locking.

    cdef int lock_write_with(self, RWLock second_lock) except -1:
        """Acquire two locks for writing at the same time.
        """
        cdef RWLock first = self, second = second_lock
        cdef int result
        # Avoid deadlocks by deterministically locking an arbitrary lock first.
        if self is second_lock:
            return self.lock_write()
        if <void*>self < <void*>second_lock:
            first, second = second_lock, self
        first.lock_write()
        # (No try-except: saving the exception state costs more than the locking itself.)
        result = second._try_lock_write()
        if result:
            first.unlock_write()
            return second._raise_cannot_upgrade(result)
        return 0

    cdef void lock_write_with_blocking(self, RWLock second_lock) noexcept:
        """Like lock_write_with() but without raising exceptions, see lock_write_blocking().
        """
        if self is second_lock:
            self.lock_write_blocking()
        elif <void*>self < <void*>second_lock:
            second_lock.lock_write_blocking()
            self.lock_write_blocking()
        else:
            self.lock_write_blocking()
            second_lock.lock_write_blocking()

    cdef void unlock_write_with(self, RWLock second_lock) noexcept:
        """Release two locks for writing after locking them at the same time.
        """
        # Avoid deadlocks by deterministically locking an arbitrary lock first.
        if self is second_lock:
            self.unlock_write()
        elif <void*>self < <void*>second_lock:
            self.unlock_write()
            second_lock.unlock_write()
        else:
            second_lock.unlock_write()
            self.unlock_write()
