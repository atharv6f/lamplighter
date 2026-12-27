// Waiting for the owner's finger inside the app's own card. Apple's view for
// it, `LAAuthenticationView`, takes the place of the box macOS would put up:
// it is given the context that is asked, and shows the mark to touch.

import AppKit
import LocalAuthentication
import LocalAuthenticationEmbeddedUI
import Ports
import Security

/// Waits for a finger, and is the view that says where to touch.
///
/// A context whose view is on no screen would have macOS put its own box up,
/// so nothing is asked until `view` is in a window that is in front.
@MainActor public final class FingerMark: FingerWait {
    /// The mark. The card that waits puts it on the screen.
    public let view = NSView()
    private let keys: EnclaveKey

    /// The mark whose touch signs with these keys.
    public init(keys: EnclaveKey) {
        self.keys = keys
        view.setAccessibilityHidden(true)
    }

    /// Whether Touch ID can be used now.
    public func canWait() -> Bool {
        LAContext().canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
    }

    /// Waits for the finger, then signs on that touch alone.
    public func waitAndSign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        guard await keys.heldKeys().contains(id) else { return .keyNotHeld }
        switch await touch(reason: reason) {
        case .touched(let context):
            return await keys.sign(bytes, withKey: id, confirmedIn: context)
        case .cancelled: return .cancelled
        case .notPossible: return .notPossible
        }
    }

    /// Waits for the finger alone.
    public func waitForOwner(reason: String) async -> PresenceAnswer {
        switch await touch(reason: reason) {
        case .touched: .confirmedByTouchID
        case .cancelled: .cancelled
        case .notPossible: .notPossible
        }
    }

    private func touch(reason: String) async -> Touch {
        guard canWait(), let finger = Self.fingerOnly() else { return .notPossible }
        guard await isOnScreen() else { return Task.isCancelled ? .cancelled : .notPossible }
        guard NSApp.isActive, view.window?.isKeyWindow == true else { return .cancelled }
        let asked = AskedContext(context: LAContext())
        show(LAAuthenticationView(context: asked.context, controlSize: .small))
        defer { show(nil) }
        let confirmed = await withTaskCancellationHandler {
            await withCheckedContinuation { answer in
                asked.context.evaluateAccessControl(
                    finger, operation: .useKeySign, localizedReason: reason
                ) { success, error in
                    answer.resume(returning: success && error == nil)
                }
            }
        } onCancel: {
            asked.context.invalidate()
        }
        return confirmed && !Task.isCancelled ? .touched(asked) : .cancelled
    }

    /// SwiftUI puts the view in its window a moment after the card is given
    /// the turn. A second is far more than that takes.
    private func isOnScreen() async -> Bool {
        for _ in 0..<20 {
            if view.window != nil { return true }
            guard (try? await Task.sleep(for: .milliseconds(50))) != nil else { return false }
        }
        return false
    }

    private func show(_ mark: NSView?) {
        view.subviews.forEach { $0.removeFromSuperview() }
        guard let mark else { return }
        mark.frame = view.bounds
        mark.autoresizingMask = [.width, .height]
        view.addSubview(mark)
    }

    /// Only the fingers enrolled now. With the password allowed too, macOS
    /// would take the touch the same way, but a password has no place to be
    /// typed in the card.
    private static func fingerOnly() -> SecAccessControl? {
        SecAccessControlCreateWithFlags(
            nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
            [.privateKeyUsage, .biometryCurrentSet], nil)
    }
}

/// How one wait ended.
private enum Touch {
    case touched(AskedContext)
    case cancelled
    case notPossible
}

/// A context macOS was asked with. Apple allows its calls from any thread, but
/// does not say so in its type.
struct AskedContext: @unchecked Sendable {
    let context: LAContext
}
