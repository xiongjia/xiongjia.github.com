// Browser loader: import the wasm-bindgen output, initialise it, then call
// `run()` which starts the shared GPUI views.
const status = document.getElementById("status");

// `just web-wasm` writes the generated bindings and the .wasm file here.
const wasmModuleUrl = "/wasm/gpui_lab_wasm.js";

async function start() {
  try {
    // The path is a runtime string, so Vite does not try to resolve it.
    const { default: init, run } = await import(/* @vite-ignore */ wasmModuleUrl);
    await init();
    run(window.location.origin);
    // `run()` starts graphics initialisation asynchronously, so removing the
    // loader only means the module loaded; the title records that much for
    // smoke checks.
    status?.remove();
    document.title = "GPUI Lab (running)";
  } catch (error) {
    if (status) {
      status.textContent = `Failed to start: ${error}`;
    }
    console.error(error);
  }
}

start();
