
import uiautomator2 as u2
from pathlib import Path
import time

d = u2.connect()

output = Path("playground/android_test")
output.mkdir(parents=True, exist_ok=True)

print("Connected:", d.info)

# Open Settings
d.app_stop("com.android.settings")

start = time.perf_counter()

d.app_start("com.android.settings")

# Locate a UI element
network = d(text="Network & internet")

assert network.wait(timeout=15), "Settings did not load"

# Automatically click the element
network.click()

assert d(text="Internet").wait(timeout=15), "Navigation failed"

duration = time.perf_counter() - start

# Save screenshot
d.screenshot(str(output / "screen.png"))

# Save UI hierarchy
(output / "hierarchy.xml").write_text(
    d.dump_hierarchy()
)

print("SUCCESS")
print(f"Completion time: {duration:.2f}s")
