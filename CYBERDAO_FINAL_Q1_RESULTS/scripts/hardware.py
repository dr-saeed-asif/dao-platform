"""D15: hardware block for run manifests (CPU, GPU, RAM, and where Ollama placed each model).

Standard library only, so it works in the AI service virtualenv. Every field is best effort:
a probe that fails records its error instead of aborting the run.

    from hardware import hardware_block; manifest['hardware'] = hardware_block(ollama_url)
    python hardware.py            # print the block for this machine
"""
import ctypes
import datetime
import json
import os
import platform
import subprocess
import sys
import urllib.request


def _cpu():
    name = platform.processor()
    try:
        if sys.platform == 'win32':
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'HARDWARE\DESCRIPTION\System\CentralProcessor\0') as key:
                name = winreg.QueryValueEx(key, 'ProcessorNameString')[0].strip()
        elif os.path.exists('/proc/cpuinfo'):
            name = next(l.split(':', 1)[1].strip() for l in open('/proc/cpuinfo') if l.startswith('model name'))
        elif sys.platform == 'darwin':
            name = subprocess.run(['sysctl', '-n', 'machdep.cpu.brand_string'], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception as exc:
        return {'model': name or None, 'logical_cores': os.cpu_count(), 'error': type(exc).__name__}
    return {'model': name or None, 'logical_cores': os.cpu_count(), 'architecture': platform.machine()}


def _ram():
    try:
        if sys.platform == 'win32':
            class Status(ctypes.Structure):
                _fields_ = [('length', ctypes.c_ulong), ('load', ctypes.c_ulong), ('total', ctypes.c_ulonglong),
                            ('available', ctypes.c_ulonglong), ('page_total', ctypes.c_ulonglong), ('page_available', ctypes.c_ulonglong),
                            ('virtual_total', ctypes.c_ulonglong), ('virtual_available', ctypes.c_ulonglong), ('extended', ctypes.c_ulonglong)]
            s = Status()
            s.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            total, available = s.total, s.available
        elif os.path.exists('/proc/meminfo'):
            info = {l.split(':')[0]: int(l.split()[1]) * 1024 for l in open('/proc/meminfo')}
            total, available = info['MemTotal'], info.get('MemAvailable')
        else:
            total = int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=5).stdout)
            available = None
        gib = lambda b: None if b is None else round(b / 2**30, 2)
        return {'total_gib': gib(total), 'available_gib_at_capture': gib(available)}
    except Exception as exc:
        return {'error': type(exc).__name__}


def _gpus():
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total,memory.used,driver_version',
                              '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return {'nvidia': [], 'error': out.stderr.strip()[:200] or 'nvidia-smi failed'}
        gpus = []
        for line in out.stdout.strip().splitlines():
            name, total, used, driver = [x.strip() for x in line.split(',')]
            gpus.append({'name': name, 'memory_total_mib': int(total), 'memory_used_mib_at_capture': int(used), 'driver': driver})
        return {'nvidia': gpus}
    except FileNotFoundError:
        return {'nvidia': [], 'note': 'nvidia-smi not found (no NVIDIA GPU or driver)'}
    except Exception as exc:
        return {'nvidia': [], 'error': type(exc).__name__}


def _ollama(url):
    """Loaded models and their GPU/CPU split; a model larger than VRAM is partly offloaded to CPU."""
    if not url:
        return None
    try:
        get = lambda path: json.loads(urllib.request.urlopen(url.rstrip('/') + path, timeout=5).read())
        loaded = [{'name': m['name'], 'size_bytes': m.get('size'), 'size_vram_bytes': m.get('size_vram'),
                   'gpu_fraction': round(m['size_vram'] / m['size'], 3) if m.get('size') else None,
                   'quantization': m.get('details', {}).get('quantization_level')}
                  for m in get('/api/ps').get('models', [])]
        return {'version': get('/api/version').get('version'), 'loaded_models': loaded}
    except Exception as exc:
        return {'error': type(exc).__name__}


def hardware_block(ollama_url=None):
    return {
        'captured_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'os': platform.platform(), 'python': platform.python_version(),
        'cpu': _cpu(), 'ram': _ram(), 'gpu': _gpus(), 'ollama': _ollama(ollama_url),
    }


if __name__ == '__main__':
    print(json.dumps(hardware_block(sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:11434'), indent=2))
