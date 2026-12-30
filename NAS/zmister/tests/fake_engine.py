import sys, time
print("fake engine args:", sys.argv[1:], flush=True)
for i in range(3):
    print(f"paso {i} password=secreto{i}", flush=True)
    time.sleep(0.5)
if "--boom" in sys.argv:
    sys.exit(3)
