/* arek_state.h - which static variables are the engine's STATE (kit 1.17.0: engine_save / engine_load, arek_host_engine.c).
 *
 * A translated game keeps everything in static variables: the 68000's registers, the memory, the kit's models of the
 * chips, the project's own hooks. A saved state is those variables as they stand, byte for byte - no list of them, no
 * format per model: between AREK_STATE_ON and AREK_STATE_OFF every variable that is defined (file scope and static
 * inside a function, initialised or not; constants stay where they are) is put into sections of its own, and the engine
 * copies the sections out and back. That needs clang (Emscripten is clang): `#pragma clang section`. With another
 * compiler, in the coroutine (ASYNCIFY) build, or without -DAREK_STATE=1 the macros are empty and engine_save says no.
 *
 * AREK_KEEP in front of a variable inside the region keeps it OUT of the state: what a restored state must not bring
 * back - a pointer to malloc'ed memory (the disk images: arek_host_disk.h), a handle, a request flag of the page. A
 * state is the memory of one build: an engine built again does not take it (the engine checks), and a project whose
 * own files hold pointers to the heap marks them AREK_KEEP and sets them again after engine_load.
 * Header-only, MIT. No game data. */
#ifndef AREK_STATE_H
#define AREK_STATE_H
#if defined(AREK_STATE) && defined(__clang__) && !defined(ENGINE_ASYNC)
#define AREK_STATE_ACTIVE 1
#ifdef __APPLE__
#define AREK_STATE_ON _Pragma("clang section bss=\"__DATA,arek_sb\" data=\"__DATA,arek_sd\"")
#define AREK_KEEP __attribute__((section("__DATA,arek_keep")))
#else
#define AREK_STATE_ON _Pragma("clang section bss=\"arek_sb\" data=\"arek_sd\"")
#define AREK_KEEP __attribute__((section("arek_keep")))
#endif
#define AREK_STATE_OFF _Pragma("clang section bss=\"\" data=\"\"")
#else
#define AREK_STATE_ON
#define AREK_STATE_OFF
#define AREK_KEEP
#endif
#endif
