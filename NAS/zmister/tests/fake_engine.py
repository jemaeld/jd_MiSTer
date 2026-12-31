import json, sys, time
ev = "--json-events" in sys.argv
print("fake engine args:", sys.argv[1:], flush=True)
for i in range(3):
    if ev:
        print("@@ZM " + json.dumps({"ev": "etapa", "n": i + 1, "total": 3, "nombre": f"etapa {i + 1}"}), flush=True)
    print(f"paso {i} password=secreto{i}", flush=True)
    time.sleep(0.5)
if ev:
    print("@@ZM " + json.dumps({"ev": "update", "descargados": 7, "al_dia": 100, "fallidos": 0}), flush=True)
    print("@@ZM {roto", flush=True)                       # un evento invalido no debe tumbar nada
if "--boom" in sys.argv:
    sys.exit(3)
