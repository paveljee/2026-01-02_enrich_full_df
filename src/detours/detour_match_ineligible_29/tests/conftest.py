# Isolate NiceGUI storage before the Dashboard test imports NiceGUI.
pytest_plugins = ("src.detours.detour_ai_augment.protected.tests.pytest_plugin",)
