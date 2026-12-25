// "Keep all work on this Mac": the page's state from `privacy.keep_here`,
// and the switch's act. Switching it on is one press. Switching it off lets
// every held piece of work go on, so it passes back the mark of the held
// work as the page showed it, and the service asks for its stronger
// confirmation, listing each one.

import Foundation
import LinkRecords
import Observation
import Words

/// The keep-here page, as it is drawn.
public struct KeepHereState: Sendable, Equatable {
    /// Whether it is on.
    public let on: Bool
    /// The line under the switch: since when, or what it would do.
    public let line: AppWords
    /// The work held now, in the service's order.
    public let held: [HeldRow]
}

/// A piece of held work, as its row draws it.
public struct HeldRow: Sendable, Equatable {
    /// The chat or the job that waits. Nil when the service named neither,
    /// so the row still says what is held.
    public let name: HeldName?
    /// What it wants that would leave this Mac, in the service's words.
    public let wants: MarkedText
    /// For a job, when its catch-up time ends.
    public let lapses: AppWords?
    /// The chat's or the job's page.
    public let opens: Route?
}

/// The chat or the job that waits.
public enum HeldName: Sendable, Equatable {
    /// A chat, by its name in the side menu.
    case chat(SideChatName)
    /// A job, by its name and when it was held: "release-watch, 3:00 PM".
    case job(RecordText, AppWords)
}

/// The page, from the service's answer, with the chats the store holds to
/// name the held ones, and times said from now in the owner's zone.
public func keepHereState(
    _ answer: PrivacyKeepHereReturns, sessions: [SessionId: Session], now: Date,
    zone: DrawingZone
) -> KeepHereState {
    KeepHereState(
        on: answer.on, line: switchLine(answer, now: now, zone: zone),
        held: answer.held.map { heldRow($0, sessions: sessions, now: now, zone: zone) })
}

private func switchLine(_ answer: PrivacyKeepHereReturns, now: Date, zone: DrawingZone)
    -> AppWords
{
    guard answer.on else { return KeepHereWords.offLine }
    guard let since = answer.since else { return KeepHereWords.onLine }
    return "On since " + StatusTimes.short(since.date, now: now, zone: zone) + ". "
        + KeepHereWords.onLine
}

private func heldRow(
    _ work: HeldWork, sessions: [SessionId: Session], now: Date, zone: DrawingZone
) -> HeldRow {
    let lapses = work.lapsesAt.map {
        KeepHereWords.runsWhenOff + StatusTimes.short($0.date, now: now, zone: zone) + "."
    }
    if let job = work.job {
        return HeldRow(
            name: .job(
                RecordText(job.job.rawValue),
                StatusTimes.short(work.since.date, now: now, zone: zone)),
            wants: work.wants, lapses: lapses, opens: .job(job.job))
    }
    if let session = work.session {
        return HeldRow(
            name: .chat(sessions[session].map(chatName) ?? .unnamed), wants: work.wants,
            lapses: lapses, opens: .chat(session))
    }
    return HeldRow(name: nil, wants: work.wants, lapses: lapses, opens: nil)
}

/// The switch's act, as the keep-here page sends it.
@MainActor @Observable public final class KeepHereSwitch {
    /// The act. None on the reader, which takes no act.
    public let control: ActControl<PrivacySetKeepHereParams, PrivacySetKeepHereReturns>?
    @ObservationIgnored private let loader: ReadLoader

    /// The switch of the source whose act runner and loader these are.
    public init(acts: ActRunner?, loader: ReadLoader) {
        control = acts?.control(for: Calls.privacySetKeepHere)
        self.loader = loader
    }

    /// The service's answer the page shows now.
    public var shown: PrivacyKeepHereReturns? {
        guard
            case .loaded(let answer) = loader.state(Calls.privacyKeepHere, PrivacyKeepHereParams())
        else { return nil }
        return answer
    }

    /// Switches it on. Nothing is released, so the mark of the held work is
    /// not needed.
    public func turnOn() async {
        await control?.press(PrivacySetKeepHereParams(on: true, heldHash: nil))
    }

    /// Switches it off, passing back the mark of the held work as the page
    /// shows it. If the list moves before the act goes again by itself, it
    /// does not go: the owner saw another list.
    public func turnOff() async {
        guard let control, let held = shown?.heldHash else { return }
        await control.press(
            PrivacySetKeepHereParams(on: false, heldHash: held),
            stillAsShown: { [weak self] in self?.shown?.heldHash == held })
    }

    /// The switch drawn away from its page, on the status page or in the
    /// menu bar's panel, was pressed. Switching on is sent. Switching off
    /// sends nothing: it opens the keep-here page, where the owner sees what
    /// would go on before switching off there.
    public func switchedAway(to on: Bool, open: (Route) -> Void) async {
        guard on else {
            open(.keepHere)
            return
        }
        await turnOn()
    }

    /// The switch in the menu bar's panel was pressed: as away from its
    /// page, and a challenge, which the panel never draws, opens the
    /// keep-here page in the main window, where its card is drawn.
    public func switchedInPanel(to on: Bool, open: (Route) -> Void) async {
        await switchedAway(to: on, open: open)
        if control?.card != nil { open(.keepHere) }
    }

    /// The owner pressed the confirming control of the service's challenge.
    public func confirm() async {
        await control?.pressConfirming()
    }

    /// The held work the page shows changed. A prompt for a proof that is up
    /// is taken back: the owner would confirm a list they did not see.
    public func heldChanged() {
        control?.recordChanged()
    }
}
