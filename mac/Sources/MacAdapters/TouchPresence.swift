// Asking the owner to show they are at the Mac, with Touch ID or the Mac's
// password. It asks in two prompts so it knows which was used: first one
// that only the fingers enrolled now can answer, then, when the owner
// presses "Use Password..." or the Mac has no Touch ID, one that only the
// Mac's password can answer. Neither allows the Apple Watch, which macOS's
// usual combined policy would also look for.

import Foundation
import LocalAuthentication
import Ports
import Security

/// Asks macOS whether the owner is here.
public actor TouchPresence: PresenceCheck {
    private let makePrompt: @Sendable () -> any PresencePrompt
    /// The prompt that is up, if any.
    private var showing: (prompt: any PresencePrompt, end: FirstAnswer<PresencePromptEnd>)?
    /// Moves on with every ask and every stop. An ask whose number is no
    /// longer this one was stopped: whatever its prompt says, it counts for
    /// nothing, and it shows no second prompt.
    private var asks = 0

    /// The check, on the Mac's own prompt.
    public init() {
        self.init { SystemPresencePrompt() }
    }

    /// The check with the prompt replaced, so a test can answer it without a
    /// person at the Mac.
    init(makePrompt: @escaping @Sendable () -> any PresencePrompt) {
        self.makePrompt = makePrompt
    }

    /// Asks for Touch ID, and for the Mac's password when the owner chose it
    /// or Touch ID cannot be used. Only a prompt that said "confirmed"
    /// confirms; every other end is `.cancelled`, or `.notPossible` when the
    /// Mac has no password to ask for.
    public func ask(reason: String) async -> PresenceAnswer {
        takeBack()
        let ask = asks
        switch await show(.touchID, reason: reason, for: ask) {
        case .confirmed: return .confirmedByTouchID
        case .passwordInstead: break
        case .cannotAsk: return .notPossible
        case .cancelled: return .cancelled
        }
        return await password(reason: reason, for: ask)
    }

    /// Asks for the Mac's password alone.
    public func askForPassword(reason: String) async -> PresenceAnswer {
        takeBack()
        return await password(reason: reason, for: asks)
    }

    private func password(reason: String, for ask: Int) async -> PresenceAnswer {
        switch await show(.password, reason: reason, for: ask) {
        case .confirmed: .confirmedByPassword
        case .cannotAsk: .notPossible
        case .passwordInstead, .cancelled: .cancelled
        }
    }

    /// Takes back the prompt that is up, and ends its ask unconfirmed.
    public func stopAsking() async {
        takeBack()
    }

    /// Shows one prompt for the ask. A prompt whose ask was stopped while it
    /// was up ends `.cancelled`, also if it came back confirmed or asking for
    /// the password, so a stopped ask shows no second prompt. Nothing waits
    /// between the two prompts of one ask, so no stop can come between them.
    private func show(_ step: PresenceStep, reason: String, for ask: Int) async -> PresencePromptEnd
    {
        // A new prompt each time, so a touch given for one ask is never
        // counted for the next.
        let prompt = makePrompt()
        let answer = FirstAnswer<PresencePromptEnd>()
        showing = (prompt, answer)
        prompt.show(step, reason: reason) { answer.give($0) }
        let end = await answer.wait()
        guard ask == asks else { return .cancelled }
        showing = nil
        return end
    }

    private func takeBack() {
        asks += 1
        showing?.prompt.takeBack()
        showing?.end.give(.cancelled)
        showing = nil
    }
}

/// Which of the two prompts is shown.
enum PresenceStep: Sendable, Equatable {
    /// Only the fingers enrolled on this Mac now can answer it.
    case touchID
    /// Only the Mac's password can answer it.
    case password
}

/// How one prompt ended.
enum PresencePromptEnd: Sendable, Equatable {
    /// macOS said the owner confirmed.
    case confirmed
    /// The owner pressed "Use Password...", or Touch ID cannot be used on
    /// this Mac now: ask for the password instead.
    case passwordInstead
    /// This Mac cannot show the prompt at all.
    case cannotAsk
    /// Anything else: the owner cancelled, the prompt was taken back, the
    /// check failed, or an end this app does not know.
    case cancelled
}

/// One prompt of the Mac's check. It is shown once, ends by calling its
/// reply once, and can be taken back while it is up, which ends it. Taken
/// back, it may never call its reply.
protocol PresencePrompt: AnyObject {
    /// Shows the prompt with one line of reason, inside the sentence macOS
    /// writes around it.
    func show(
        _ step: PresenceStep, reason: String, reply: @escaping @Sendable (PresencePromptEnd) -> Void
    )
    /// Takes the prompt back.
    func takeBack()
}

/// The Mac's own prompt, through LocalAuthentication, with an access control
/// that names exactly what may answer it.
final class SystemPresencePrompt: PresencePrompt {
    private let context = LAContext()

    func show(
        _ step: PresenceStep, reason: String, reply: @escaping @Sendable (PresencePromptEnd) -> Void
    ) {
        guard
            let access = SecAccessControlCreateWithFlags(
                nil, kSecAttrAccessibleWhenUnlockedThisDeviceOnly, step.allows, nil)
        else {
            reply(step == .touchID ? .passwordInstead : .cannotAsk)
            return
        }
        context.evaluateAccessControl(access, operation: .useItem, localizedReason: reason) {
            confirmed, error in
            reply(presencePromptEnd(step, confirmed: confirmed, code: (error as? LAError)?.code))
        }
    }

    func takeBack() {
        context.invalidate()
    }
}

extension PresenceStep {
    /// What may answer the prompt. Neither names the Apple Watch.
    fileprivate var allows: SecAccessControlCreateFlags {
        switch self {
        case .touchID: .biometryCurrentSet
        case .password: .devicePasscode
        }
    }
}

/// How a prompt ended, from what LocalAuthentication answered. Only an
/// explicit success with no error is `.confirmed`.
func presencePromptEnd(_ step: PresenceStep, confirmed: Bool, code: LAError.Code?)
    -> PresencePromptEnd
{
    if confirmed, code == nil {
        return .confirmed
    }
    switch (step, code) {
    // The owner chose the password, or this Mac has no Touch ID to use now.
    case (.touchID, .userFallback?), (.touchID, .biometryNotAvailable?),
        (.touchID, .biometryNotEnrolled?), (.touchID, .biometryLockout?),
        (.touchID, .biometryNotPaired?), (.touchID, .biometryDisconnected?):
        return .passwordInstead
    // With no password set, neither prompt can be answered.
    case (_, .passcodeNotSet?):
        return .cannotAsk
    default:
        return .cancelled
    }
}
