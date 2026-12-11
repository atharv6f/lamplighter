// What the watcher reads from the result of `service_state`: whether
// launchd runs the service's process, and the heartbeat file's time. The
// field names are the ones the backend gives `service status --json`.

import LinkRecords

/// The facts of one `service_state` result.
struct ServiceStateResult: Equatable {
    /// Whether launchd runs the service's process.
    let running: Bool
    /// When the service was last alive, from the heartbeat file. Nil when it
    /// has never run here.
    let lastAlive: Time?

    /// Reads the result's fields, or gives nil when they do not fit.
    init?(_ fields: [String: Json]) {
        guard case .bool(let running) = fields["running"] else { return nil }
        switch fields["heartbeat_at"] {
        case nil, .null:
            lastAlive = nil
        case .string(let text):
            guard let time = Time(text: text) else { return nil }
            lastAlive = time
        default:
            return nil
        }
        self.running = running
    }
}
