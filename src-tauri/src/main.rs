#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::process::{Child, Command};
use std::sync::Mutex;
use tauri::Manager;

struct SidecarState(Mutex<Option<Child>>);

fn spawn_engine() -> Option<Child> {
    Command::new("aavanam")
        .args(["serve", "--host", "127.0.0.1", "--port", "8420"])
        .spawn()
        .ok()
}

fn main() {
    tauri::Builder::default()
        .manage(SidecarState(Mutex::new(spawn_engine())))
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Some(state) = window.try_state::<SidecarState>() {
                    if let Ok(mut guard) = state.0.lock() {
                        if let Some(mut child) = guard.take() {
                            let _ = child.kill();
                        }
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running Aavanam desktop shell");
}
