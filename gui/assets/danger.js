// gui_web/assets/danger.js
// Robust handler for "Delete Records" danger-zone button.
// - Debounced (prevents double clicks)
// - Parses JSON only when content-type is JSON
// - Shows clear success/error toasts

let deletingAttendance = false;

export async function onDeleteAttendanceClick() {
  if (deletingAttendance) return;
  deletingAttendance = true;

  try {
    const res = await fetch("/web/danger/delete_attendance", {
      method: "POST",
      headers: { "Accept": "application/json" },
    });

    let data = null;
    const ct = (res.headers.get("content-type") || "").toLowerCase();
    if (ct.includes("application/json")) {
      try {
        data = await res.json();
      } catch {
        data = null;
      }
    }

    if (res.ok && (!data || data.ok !== false)) {
      const deletedDb = data?.deleted_db ?? 0;
      const deletedFiles = data?.deleted_files ?? 0;
      // Prefer the app's toast function when available so SPA shows the message
      if (window?.app && typeof window.app.showToast === 'function') {
        window.app.showToast(`Attendance records deleted successfully! (${deletedDb} rows, ${deletedFiles} files)`, 'success');
      } else {
        showToast("success", `Attendance records deleted successfully! (${deletedDb} rows, ${deletedFiles} files)`);
      }
    } else {
      const msg = data?.errors?.join("; ") || `HTTP ${res.status}`;
      if (window?.app && typeof window.app.showToast === 'function') {
        window.app.showToast(`Error deleting attendance records: ${msg}`, 'error');
      } else {
        showToast("error", `Error deleting attendance records: ${msg}`);
      }
    }
  } catch (err) {
    showToast("error", `Error deleting attendance records: ${String(err)}`);
  } finally {
    deletingAttendance = false;
  }
}

// Minimal toast shim; replace with your UI library call
function showToast(type, message) {
  // Example: window.toast[type](message)
  console.log(`[${type.toUpperCase()}] ${message}`);
}
