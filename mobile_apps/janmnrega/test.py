import uiautomator2 as u2

d = u2.connect("00122647H002745")

print("Current app:", d.app_current())

# Find Search Assets
button = d(text="Search Assets")

assert button.wait(timeout=10), "Button not found"

# Click automatically
button.click()

print("Click successful")