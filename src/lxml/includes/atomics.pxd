# Atomic operations on values that threads share.
#
# The atomic_*() functions change and read atomic_int values atomically, using the atomics of
# CPython, C11 or the C compiler.  Without them, they use a critical section on 'self' (the
# object that holds the value) or the GIL.
#
# load_int_relaxed() and store_int_relaxed() read and write an int atomically in free-threaded
# Python, without ordering other memory accesses.  With the GIL, they are plain reads and
# writes, so all accesses must hold the GIL.

cdef extern from * nogil:
    """
#include <stdint.h>

#ifndef LXML_ATOMICS_ENABLED
    #define LXML_ATOMICS_ENABLED 1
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

    /* UNUSED
    static int __lxml_atomic_compare_exchange(__lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value = __sync_val_compare_and_swap(value, *expected, desired);
        if (old_value != *expected) {
            *expected = old_value;
            return 0;
        }
        return 1;
    }
    */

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

    /* UNUSED
    static int __lxml_atomic_compare_exchange(__lxml_atomic_int_type *value, __lxml_nonatomic_int_type *expected, __lxml_nonatomic_int_type desired) {
        __lxml_nonatomic_int_type old_value = _InterlockedCompareExchange(value, *expected, desired);
        if (old_value != *expected) {
            *expected = old_value;
            return 0;
        }
        return 1;
    }
    */

    #ifdef LXML_DEBUG_ATOMICS
        #pragma message ("Using MSVC atomics")
    #endif

#elif PY_VERSION_HEX >= 0x030d0000
    /* Python critical section on 'self' (the object that holds the value) */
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

    /* UNUSED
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
    */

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

    /* UNUSED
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
    */

    #if defined(LXML_DEBUG_ATOMICS) && defined(_MSC_VER)
        #pragma message ("Not using atomics, using the GIL")
    #elif defined(LXML_DEBUG_ATOMICS)
        #warning "Not using atomics, using the GIL"
    #endif
#endif

#ifdef Py_GIL_DISABLED
    #define __lxml_load_int_relaxed(ptr)  _Py_atomic_load_int_relaxed(ptr)
    #define __lxml_store_int_relaxed(ptr, value)  _Py_atomic_store_int_relaxed((ptr), (value))
#else
    /* The GIL serialises the accesses. */
    #define __lxml_load_int_relaxed(ptr)  (*(ptr))
    #define __lxml_store_int_relaxed(ptr, value)  ((void) (*(ptr) = (value)))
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

    int load_int_relaxed "__lxml_load_int_relaxed" (int* ptr) noexcept
    void store_int_relaxed "__lxml_store_int_relaxed" (int* ptr, int value) noexcept
