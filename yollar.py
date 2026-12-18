"""Programın dosyalarını nerede tuttuğu.

Python ile çalışırken: bu dosyanın klasörü. Paketlenmiş .exe'de: .exe'nin yanındaki "OkeyVerileri" klasörü
(yazılamıyorsa %LOCALAPPDATA%\\OkeyVerileri). İlk açılışta hazır kalibrasyon oraya kopyalanır."""
import os
import shutil
import sys

FROZEN = bool(getattr(sys, "frozen", False))
PACKED = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))      # paketin içindeki dosyalar


def _writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, f".deneme{os.getpid()}")
        with open(probe, "w"):
            pass
        os.remove(probe)
        return True
    except OSError:
        return False


def data_dir():
    if not FROZEN:
        return os.path.dirname(os.path.abspath(__file__))
    beside = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "OkeyVerileri")
    return beside if _writable(beside) else os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "OkeyVerileri")


DATA = data_dir()


def prepare(packed=PACKED, data=DATA, frozen=FROZEN):
    """Paketli çalışmada: hazır kalibrasyonu (yoksa) ve hızlı motoru veri klasörüne koyar.

    Motor paketin dışından yüklenir: .exe her açılışta başka bir geçici klasöre açıldığı için derleme önbelleği
    (yaklaşık 10 sn) yalnızca sabit bir klasörde kalıcı olur."""
    if not frozen:
        return
    os.makedirs(data, exist_ok=True)
    first = os.path.join(packed, "varsayilan")
    if not os.path.exists(os.path.join(data, "config.json")) and os.path.exists(os.path.join(first, "config.json")):
        shutil.copytree(os.path.join(first, "templates"), os.path.join(data, "templates"), dirs_exist_ok=True)
        shutil.copy(os.path.join(first, "config.json"), os.path.join(data, "config.json"))
    engine = os.path.join(data, "motor")
    source, target = os.path.join(packed, "motor", "solver_fast.py"), os.path.join(engine, "solver_fast.py")
    if os.path.exists(source):
        os.makedirs(engine, exist_ok=True)
        with open(source, "rb") as fp:
            new = fp.read()
        old = None
        if os.path.exists(target):
            with open(target, "rb") as fp:
                old = fp.read()
        if new != old:
            temp = f"{target}.{os.getpid()}"
            with open(temp, "wb") as fp:
                fp.write(new)
            os.replace(temp, target)
        if engine not in sys.path:
            sys.path.insert(0, engine)
