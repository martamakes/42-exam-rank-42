#!/usr/bin/env python3
"""Uso: python3 test_mini_serv.py ruta/a/mini_serv.c"""
import os, re, shutil, socket, struct, subprocess, sys, tempfile, time

ALLOWED = set("write close select socket accept listen send recv bind strstr malloc realloc free "
              "calloc bzero atoi sprintf strlen exit strcpy strcat memset".split())
# No salen en la lista del subject, pero sí en el main.c que dan.
FROM_MAIN = {"htons", "htonl"}
MAC = sys.platform == "darwin"
src = os.path.abspath(sys.argv[1])
exe = os.path.join(tempfile.mkdtemp(), "mini_serv")
bad = 0

def check(name, ok, info=""):
    global bad
    bad += not ok
    print(("\033[32mOK  \033[0m " if ok else "\033[31mFAIL\033[0m ") + name + ("" if ok else "  -> " + str(info)))

def crashed(t, e, tb):
    print(f"\033[31mFAIL\033[0m el servidor ha caído o no responde (línea {tb.tb_lineno} del tester): {e}")
sys.excepthook = crashed

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

class Server:
    def __init__(self):
        self.port = free_port()
        self.p = subprocess.Popen([exe, str(self.port)], stderr=subprocess.DEVNULL)
        time.sleep(0.3)
    def client(self):
        s = socket.create_connection(("127.0.0.1", self.port), 2); time.sleep(0.1); return s
    def alive(self): return self.p.poll() is None
    def fds(self):
        if not MAC: return len(os.listdir(f"/proc/{self.p.pid}/fd"))
        out = subprocess.run(["lsof", "-a", "-p", str(self.p.pid), "-d", "0-1023", "-F", "f"], capture_output=True, text=True).stdout
        return len(re.findall(r"^f\d+", out, re.M))
    def stop(self): self.p.kill(); self.p.wait()

def read(s, wait=0.3):
    s.settimeout(wait); out = b""
    try:
        while True:
            d = s.recv(65536)
            if not d: break
            out += d
    except OSError: pass
    return out.decode()

def expect(name, s, want):
    got = read(s); check(name, got == want, f"esperado {want!r}, recibido {got[:200]!r}")

r = subprocess.run(["gcc", "-Wall", "-Wextra", "-Werror", "-fno-builtin", "-U_FORTIFY_SOURCE", "-D_FORTIFY_SOURCE=0",
                    *(["-Wno-deprecated-declarations"] if MAC else []), src, "-o", exe])
check("compila con -Wall -Wextra -Werror", r.returncode == 0)
if r.returncode: sys.exit(1)
check("sin #define", not re.search(r"^\s*#\s*define", open(src).read(), re.M))
syms = subprocess.run(["nm", "-u", exe], capture_output=True, text=True).stdout
used = {l.split()[-1].split("@")[0] for l in syms.splitlines() if l.strip()}
if MAC:  # en macOS los símbolos llevan un "_" delante y a veces un sufijo "$..."
    used = {re.sub(r"^_", "", u).split("$")[0] for u in used} - {"dyld_stub_binder"}
forb = {u for u in used if not u.startswith("_")} - ALLOWED - FROM_MAIN
check("solo funciones permitidas", not forb, forb)

r = subprocess.run([exe], capture_output=True, text=True, timeout=3)
check("sin argumentos", (r.returncode, r.stderr) == (1, "Wrong number of arguments\n"), r)
busy = socket.socket(); busy.bind(("127.0.0.1", 0)); busy.listen()
try:
    r = subprocess.run([exe, str(busy.getsockname()[1])], capture_output=True, text=True, timeout=3)
    check("puerto ocupado -> Fatal error", (r.returncode, r.stderr) == (1, "Fatal error\n"), r)
except subprocess.TimeoutExpired: check("puerto ocupado -> Fatal error", False, "no termina")
busy.close()

s = Server(); base = s.fds()
a = s.client(); b = s.client(); c = s.client()
expect("llegadas: el cliente 0 ve al 1 y al 2", a, "server: client 1 just arrived\nserver: client 2 just arrived\n")
expect("llegadas: el cliente 1 solo ve al 2", b, "server: client 2 just arrived\n")
expect("el que llega no recibe su propio aviso", c, "")
a.sendall(b"hola\n")
expect("mensaje simple", b, "client 0: hola\n"); expect("mensaje simple (otro cliente)", c, "client 0: hola\n")
expect("el autor no recibe su mensaje", a, "")
b.sendall(b"uno\ndos\n\ntres\n")
expect("varias lineas: prefijo en cada una", a, "client 1: uno\nclient 1: dos\nclient 1: \nclient 1: tres\n"); read(c)
a.sendall(b"par"); time.sleep(0.2); expect("linea incompleta: aun no se envia", b, "")
a.sendall(b"tida\n"); expect("linea partida en dos envios", b, "client 0: partida\n"); read(c)
big = "x" * 200000
a.sendall(big.encode() + b"\n"); got = read(b, 1.5)
check("linea de 200000 caracteres", got == f"client 0: {big}\n", f"{len(got)} bytes"); read(c, 1)
b.close(); time.sleep(0.2)
expect("salida: aviso a los demas", a, "server: client 1 just left\n"); read(c)
d = s.client(); expect("el id no se reutiliza", a, "server: client 3 just arrived\n")
for x in (a, c, d): x.close()
time.sleep(0.4)
check("sin fugas de fd", s.alive() and s.fds() == base, "server caido" if not s.alive() else f"{base} -> {s.fds()}")
s.stop()

s = Server(); a = s.client(); lazy = s.client(); c = s.client(); read(a); read(c)
ok = True
try:
    a.settimeout(5)
    for _ in range(300): a.sendall(b"y" * 50000 + b"\n"); 
    time.sleep(0.5)
    n = s.client(); time.sleep(0.2); n.close()
except OSError as e: ok = False
check("cliente perezoso no bloquea ni tumba el server", ok and s.alive(), "bloqueado o caido")
s.stop()

s = Server(); a = s.client(); z = s.client(); read(a); a.settimeout(6)
total = 0
try:
    a.sendall((b"z" * 50000 + b"\n") * 200); time.sleep(0.5); z.settimeout(3)
    while total < 200:
        d = z.recv(1 << 20)
        if not d: break
        total += d.count(b"\n")
except OSError: pass
check("cliente lento: al final recibe las 200 lineas", total == 200, f"{total}/200")
s.stop()

s = Server(); a = s.client(); cs = [s.client() for _ in range(20)]
for x in cs: x.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
a.sendall(b"m\n" * 500)
for x in cs: x.close()
try: a.sendall(b"m\n" * 500)
except OSError: pass
time.sleep(0.5)
check("20 clientes se cortan de golpe: el server sobrevive", s.alive(), f"codigo {s.p.poll()}")
s.stop()
if MAC and shutil.which("leaks"):
    s = Server(); cs = [s.client() for _ in range(4)]
    for x in cs: x.sendall(b"hola\nuno\ndos\nsin terminar")
    time.sleep(0.5)
    for x in cs: x.close()
    time.sleep(0.5)
    r = subprocess.run(["leaks", str(s.p.pid)], capture_output=True, text=True)
    if r.returncode in (0, 1): check("sin fugas de memoria (leaks)", r.returncode == 0, r.stdout[-600:])
    else: print("AVISO: leaks no ha podido analizar el proceso: " + r.stderr.strip()[-200:])
    s.stop()
elif shutil.which("valgrind"):
    log = exe + ".vg"; port = free_port()
    p = subprocess.Popen(["valgrind", "--leak-check=full", f"--log-file={log}", exe, str(port)], stderr=subprocess.DEVNULL)
    cs = []; end = time.time() + 15
    while len(cs) < 4 and time.time() < end:
        try: cs.append(socket.create_connection(("127.0.0.1", port), 2))
        except OSError: time.sleep(0.2)
    time.sleep(0.5)
    for x in cs: x.sendall(b"hola\nuno\ndos\nsin terminar")
    time.sleep(0.7)
    for x in cs: x.close()
    time.sleep(1); p.terminate()
    try: p.wait(10)
    except subprocess.TimeoutExpired: p.kill(); p.wait()
    out = open(log).read()
    use = re.search(r"in use at exit: ([\d,]+) bytes", out); err = re.search(r"ERROR SUMMARY: ([\d,]+)", out)
    use = use and use[1]; lost = re.findall(r"(?:definitely|indirectly|possibly) lost: ([1-9][\d,]*) bytes", out)
    check("sin fugas de memoria (valgrind)", len(cs) == 4 and use == "0", f"{use} bytes sin liberar")
    check("sin errores de memoria (valgrind)", len(cs) == 4 and err and (err[1] == "0" or lost and "Invalid" not in out and "uninit" not in out), out[-600:])
else:
    print("AVISO: no hay valgrind ni leaks, no se comprueban las fugas de memoria")

print("\nTODO OK" if not bad else f"\n{bad} fallo(s)"); sys.exit(bool(bad))
