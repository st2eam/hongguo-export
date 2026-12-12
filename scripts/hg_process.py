"""Own a gated worker and all of its Windows subprocesses."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import signal
import subprocess
import sys
import threading
import time


if os.name == "nt":
    import ctypes
    from ctypes import wintypes as w

    class _BasicLimit(ctypes.Structure):
        _fields_ = [("per_process_time", ctypes.c_longlong), ("per_job_time", ctypes.c_longlong),
                    ("flags", w.DWORD), ("min_working_set", ctypes.c_size_t),
                    ("max_working_set", ctypes.c_size_t), ("process_limit", w.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", w.DWORD), ("scheduling", w.DWORD)]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [("basic", _BasicLimit), ("io_counters", ctypes.c_ulonglong * 6),
                    ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                    ("peak_process_memory", ctypes.c_size_t), ("peak_job_memory", ctypes.c_size_t)]

    class _Accounting(ctypes.Structure):
        _fields_ = [("total_user_time", ctypes.c_longlong), ("total_kernel_time", ctypes.c_longlong),
                    ("period_user_time", ctypes.c_longlong), ("period_kernel_time", ctypes.c_longlong),
                    ("total_page_faults", w.DWORD), ("total_processes", w.DWORD),
                    ("active_processes", w.DWORD), ("terminated_processes", w.DWORD)]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def _api(name, restype, *argtypes):
        fn = getattr(_kernel, name)
        fn.argtypes = argtypes
        fn.restype = restype
        return fn

    _create_job = _api("CreateJobObjectW", w.HANDLE, w.LPVOID, w.LPCWSTR)
    _set_job = _api("SetInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD)
    _query_job = _api("QueryInformationJobObject", w.BOOL, w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD, w.LPVOID)
    _assign = _api("AssignProcessToJobObject", w.BOOL, w.HANDLE, w.HANDLE)
    _open_process = _api("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    _terminate_job = _api("TerminateJobObject", w.BOOL, w.HANDLE, w.UINT)
    _close = _api("CloseHandle", w.BOOL, w.HANDLE)

    class _WindowsJob:
        def __init__(self, pid: int):
            self.handle = _create_job(None, None)
            if not self.handle:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                limits = _ExtendedLimit()
                limits.basic.flags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                if not _set_job(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                    raise ctypes.WinError(ctypes.get_last_error())
                process = _open_process(0x0100 | 0x0001, False, pid)  # SET_QUOTA | TERMINATE
                if not process:
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    if not _assign(self.handle, process):
                        raise ctypes.WinError(ctypes.get_last_error())
                finally:
                    _close(process)
            except BaseException:
                self.close()
                raise

        def active(self) -> int:
            accounting = _Accounting()
            if not _query_job(self.handle, 1, ctypes.byref(accounting), ctypes.sizeof(accounting), None):
                raise ctypes.WinError(ctypes.get_last_error())
            return accounting.active_processes

        def stop(self) -> None:
            if self.active() and not _terminate_job(self.handle, 1):
                raise ctypes.WinError(ctypes.get_last_error())
            until = time.monotonic() + 8
            while self.active():
                if time.monotonic() >= until:
                    raise RuntimeError("后台进程未能及时退出，请稍后检查任务。")
                time.sleep(.025)

        def close(self) -> None:
            if self.handle:
                _close(self.handle)
                self.handle = None


class WorkerProcess:
    def __init__(self, script: Path):
        self.events = queue.Queue()
        executable = Path(sys.executable)
        if getattr(sys, "frozen", False):
            worker = executable.parent / "worker" / "HongguoWorker.exe"
            if not worker.is_file():
                raise RuntimeError("便携版缺少 worker 组件，请完整解压 ZIP 后再启动。")
            command = [str(worker), "--worker"]
        else:
            if os.name == "nt" and executable.name.lower() == "pythonw.exe":
                console = executable.with_name("python.exe")
                if console.is_file():
                    executable = console
            command = [str(executable), "-u", str(script), "--worker"]
        options = ({"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt"
                   else {"start_new_session": True})
        self.process = subprocess.Popen(command,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                                        bufsize=1, **options)
        self.job = None
        try:
            if os.name == "nt":
                self.job = _WindowsJob(self.process.pid)
        except OSError as exc:
            self.process.kill()
            self.process.wait(timeout=5)
            self.process.stdin.close()
            self.process.stdout.close()
            code = getattr(exc, "winerror", None) or exc.errno
            raise RuntimeError(f"无法安全管理下载进程（Windows 错误 {code}）。请在普通 Windows 桌面会话重试。") from exc
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        try:
            for raw in self.process.stdout:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(event, dict) and "type" in event:
                    self.events.put(event)
        finally:
            self.events.put(None)

    def send(self, line: str) -> None:
        try:
            self.process.stdin.write(line + "\n")
            self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            # The process may have already delivered a terminal event.
            pass

    def wait(self) -> int:
        return self.process.wait(timeout=10)

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop()
        else:
            try:
                os.killpg(self.process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        self.wait()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        try:
            if self.process.poll() is None:
                self.stop()
            elif self.job is not None:
                self.job.stop()
        finally:
            if self.job is not None:
                self.job.close()
            try:
                self.process.stdin.close()
            except OSError:
                pass
            self.reader.join(timeout=2)
            if not self.reader.is_alive():
                self.process.stdout.close()
