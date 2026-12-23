// The field for a secret, such as a key the owner pastes in once. What is
// typed lives in the field's own box of bytes, never in a screen's state, so
// no screen can keep it, show it or send it anywhere but to its step. The box
// empties when the step takes the secret, when the field leaves the screen
// (the page is left, or the window closes), and when the Mac locks.

import Foundation
import SwiftUI
import Words

/// What the secret's field holds, until its step takes it.
@MainActor @Observable
public final class SecretBox {
    private var bytes: [UInt8] = []
    @ObservationIgnored private var lockWatch: LockWatch?

    /// An empty box, which empties itself whenever the Mac locks.
    public init() {
        lockWatch = LockWatch { [weak self] in self?.clear() }
    }

    /// Whether nothing is typed, for the screen to turn its step on or off.
    public var isEmpty: Bool { bytes.isEmpty }

    /// Whether what is typed starts so. A key's start says whose key it is,
    /// and gives nothing of the key away.
    public func starts(with start: String) -> Bool { bytes.starts(with: start.utf8) }

    /// Gives the secret to the step that sends it, and empties the box.
    public func take() -> [UInt8] {
        let taken = bytes
        clear()
        return taken
    }

    /// Gives the secret to a step that may fail, and keeps it in the box, so
    /// the owner can press again without typing it again. For a secret its
    /// maker shows only once.
    public func lend() -> [UInt8] { bytes }

    /// Empties the box. The bytes are written over before they are let go,
    /// so the box's own memory does not keep the secret. Swift cannot reach
    /// the copies the text field made while the owner typed.
    public func clear() {
        for index in bytes.indices { bytes[index] = 0 }
        bytes.removeAll()
    }

    /// The text the field shows and edits, read from the bytes each time.
    /// Each edit writes over the bytes before it, so a key pressed and
    /// deleted does not stay behind in the box's memory.
    var text: String {
        get { String(decoding: bytes, as: UTF8.self) }
        set {
            clear()
            bytes = Array(newValue.utf8)
        }
    }
}

/// The field for a secret.
public struct SecretField: View {
    let name: AppWords
    @Bindable var box: SecretBox

    /// The field, called `name` by VoiceOver, holding what is typed in `box`.
    /// A page with no words beside the field puts `emptyWords` on it.
    public init(_ name: AppWords, box: SecretBox) {
        self.name = name
        self.box = box
    }

    /// The Mac's own secure field, in the canvas's look.
    public var body: some View {
        // With no prompt of its own the field would show its name in the ink
        // of typed text, as if a secret were in it.
        SecureField(text: $box.text, prompt: Text(verbatim: "")) { Text(verbatim: name.text) }
            .accessibilityLabel(Text(verbatim: name.text))
            .fieldLook()
            .onDisappear { box.clear() }
    }
}

/// Calls its action when the Mac's screen locks. macOS tells every program
/// by a notice between programs. A program that is not in front gets such
/// notices only when it comes back to the front, unless it asks for them at
/// once, and the box must empty while the Mac is locked, not after.
@MainActor
private final class LockWatch: NSObject {
    private let onLock: @MainActor () -> Void

    init(onLock: @escaping @MainActor () -> Void) {
        self.onLock = onLock
        super.init()
        DistributedNotificationCenter.default().addObserver(
            self, selector: #selector(screenLocked), name: screenIsLocked, object: nil,
            suspensionBehavior: .deliverImmediately)
    }

    isolated deinit {
        DistributedNotificationCenter.default().removeObserver(self)
    }

    @objc private func screenLocked(_ notice: Notification) {
        onLock()
    }
}

/// The name of the notice macOS sends when the screen locks.
private let screenIsLocked = Notification.Name("com.apple.screenIsLocked")
