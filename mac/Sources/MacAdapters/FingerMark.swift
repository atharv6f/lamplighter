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
    private let holdsKey: @Sendable (String) async -> Bool
    private let sign: Sign

    /// Signs the bytes with the key of that id, on a confirmation given already.
    public typealias Sign =
        @Sendable (_ bytes: [UInt8], _ id: String, AskedContext) async ->
        Signing

    /// The mark whose touch signs through these.
    public init(holdsKey: @escaping @Sendable (String) async -> Bool, sign: @escaping Sign) {
        self.holdsKey = holdsKey
        self.sign = sign
        view.setAccessibilityHidden(true)
    }

    /// Whether Touch ID can be used now.
    public func canWait() -> Bool {
        LAContext().canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: nil)
    }

    /// Waits for the finger, then signs on that touch alone.
    public func waitAndSign(_ bytes: [UInt8], withKey id: String, reason: String) async -> Signing {
        guard await holdsKey(id) else { return .keyNotHeld }
        switch await touch(reason: reason) {
        case .touched(let context):
            return await sign(bytes, id, context)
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
        guard isInFront else { return .cancelled }
        let asked = AskedContext(context: LAContext())
        let answer = FirstAnswer<Bool>()
        let takeBack: @Sendable () -> Void = {
            asked.context.invalidate()
            answer.give(false)
        }
        show(LAAuthenticationView(context: asked.context, controlSize: .small))
        let leaving = whenLeavingTheFront(takeBack)
        defer {
            leaving.forEach(NotificationCenter.default.removeObserver)
            show(nil)
        }
        let confirmed = await withTaskCancellationHandler {
            asked.context.evaluateAccessControl(
                finger, operation: .useKeySign, localizedReason: reason
            ) { success, error in
                answer.give(success && error == nil)
            }
            return await answer.wait()
        } onCancel: {
            takeBack()
        }
        // Asked again, since the touch may come in the moment the window left.
        return confirmed && !Task.isCancelled && isInFront ? .touched(asked) : .cancelled
    }

    /// Whether the mark can be seen, whole, in the window the owner works in.
    private var isInFront: Bool {
        NSApplication.shared.isActive && view.window?.isKeyWindow == true
            && !view.isHiddenOrHasHiddenAncestor
            && view.visibleRect.insetBy(dx: -1, dy: -1).contains(view.bounds)
    }

    /// Ends the wait the moment another window or app takes the keys: the next
    /// touch may be meant for that.
    private func whenLeavingTheFront(_ takeBack: @escaping @Sendable () -> Void)
        -> [any NSObjectProtocol]
    {
        let left: [(Notification.Name, Any?)] = [
            (NSWindow.didResignKeyNotification, view.window),
            (NSApplication.didResignActiveNotification, nil),
        ]
        return left.map { name, object in
            NotificationCenter.default.addObserver(forName: name, object: object, queue: nil) { _ in
                takeBack()
            }
        }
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
