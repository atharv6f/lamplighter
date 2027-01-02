// The bands across the top of a shell's page: what the service's state means
// for what the page shows. A shell drawn from the reader always carries the
// reader's band, and one drawn from the trial copy the trial copy's, so
// neither is ever taken for the owner's own live Lamplighter.

import LinkRecords
import Words

/// One band over the page.
public enum ShellBand: Sendable, Equatable {
    /// The owner turned the service off in System Settings.
    case turnedOff
    /// The installed app's service doesn't start in this version, and there is
    /// no earlier one to go back to.
    case doesNotStart
    /// launchd runs the process and its socket does not open yet.
    case starting
    /// The service reads the runs a kill left open, this many, before it
    /// answers messages.
    case reading(runs: Int)
    /// The service keeps messages and runs nothing: since when, and how
    /// many it kept, when the status says.
    case safeMode(SafeModeFacts?)
    /// A model on this Mac that chats or jobs would use does not answer.
    case modelDown(ModelDown)
    /// The page shows the reader's saved history. The service was last
    /// alive at this time.
    case reader(lastAlive: Time)
    /// A link dropped and the page shows what was held. Not drawn.
    case reconnecting
    /// Linked, and the stream has not caught up. Not drawn.
    case catchingUp
    /// The status holds a state this app does not know. Its name is a
    /// name from the code, so the band does not show it. Not drawn.
    case notKnown(ServiceState)
    /// A change could not be read, so the store was read again from now.
    /// Not drawn.
    case readAgain
    /// The page shows the trial copy, with its own limits for a day.
    case trial(cap: Money?, capRuns: Int?)
}

/// Which source a shell is drawn from.
public enum ShellSource: Sendable, Equatable {
    /// The owner's own service.
    case main
    /// The reader, while the service is not running since a time.
    case reader(lastAlive: Time)
    /// The trial copy.
    case trial
}

/// The bands over a shell's page, top first, from the main source's state,
/// the source the shell is drawn from, that source's store, the model that
/// chats or jobs miss, and what keeps the service of an installed app from
/// running.
@MainActor public func shellBands(
    state: WatcherState, source: ShellSource, store: Store, modelDown: ModelDown? = nil,
    fault: InstalledFault? = nil
) -> [ShellBand] {
    let drawnFrom: [ShellBand]
    switch source {
    case .reader(let lastAlive):
        return faultBand(fault) + [.reader(lastAlive: lastAlive)]
    case .trial:
        drawnFrom =
            store.status.map { [.trial(cap: $0.today.cap, capRuns: $0.today.capRuns)] } ?? []
    case .main:
        drawnFrom =
            faultBand(fault)
            + mainBands(state, status: store.status, modelDown: modelDown)
    }
    return drawnFrom + (store.readAgainAfterBreaches ? [.readAgain] : [])
}

private func faultBand(_ fault: InstalledFault?) -> [ShellBand] {
    switch fault {
    case .turnedOff: [.turnedOff]
    case .doesNotStart: [.doesNotStart]
    case nil: []
    }
}

private func mainBands(_ state: WatcherState, status: Status?, modelDown: ModelDown?)
    -> [ShellBand]
{
    switch state {
    case .starting: return [.starting]
    case .reconnecting: return [.reconnecting]
    case .catchingUp: return [.catchingUp]
    case .reading: return [.reading(runs: status?.working.count ?? 0)]
    case .safeMode: return [.safeMode(status?.safeMode)]
    // The model's band says what the down model means for the work, which
    // only a service that serves does.
    case .serving: return modelDown.map { [.modelDown($0)] } ?? []
    case .notKnown(let value): return [.notKnown(value)]
    default: return []
    }
}

extension ShellBand {
    /// What the band says, in the canvas's words where the canvas draws
    /// the case, with times in the zone given.
    public func words(in zone: DrawingZone) -> AppWords {
        switch self {
        case .turnedOff: InstalledServiceWords.turnedOff
        case .doesNotStart: InstalledServiceWords.doesNotStart
        case .starting: "Lamplighter is starting. This takes a few seconds."
        case .reading(let runs):
            "Lamplighter is back. It is checking "
                + (runs == 1 ? "1 run that was" : "\(countWords(runs)) runs that were")
                + " cut off, so that nothing is done twice."
                + " Your messages are kept and answered after that."
        case .safeMode(let facts):
            "Safe mode. Lamplighter takes your messages but does no work."
                + (facts.map { keptWords($0, zone: zone) } ?? "")
        case .modelDown(let down):
            awayName(down.work) + " is not answering, since "
                + clockTime(down.since.date, in: zone) + ". " + withoutIt(down.work)
                + (down.ownersApp.map { " " + startsAgain($0) } ?? "")
        case .reader(let lastAlive):
            "Lamplighter is not running. It was last alive at "
                + clockTime(lastAlive.date, in: zone) + ". You are reading saved history."
        case .reconnecting:
            "Reconnecting to Lamplighter. Counts and lists may be out of date until it is back."
        case .catchingUp: "Catching up with what changed while this app was away"
        case .notKnown:
            "Lamplighter is in a state this app does not know, so this app may be older than"
                + " Lamplighter. Build the app again from your Lamplighter folder."
        case .readAgain:
            "A change could not be read. What this app shows was read again from Lamplighter."
        case .trial(let cap, let capRuns):
            "Trial copy. Its own data and chats" + trialLimits(cap, capRuns)
                + ". Nothing here touches your real Lamplighter."
        }
    }

    private func awayName(_ work: WorkWithoutIt) -> AppWords {
        switch work {
        case .stops, .waitsOnThisMac: "The model on this Mac"
        case .goesToAnother: "Your main model"
        }
    }

    private func withoutIt(_ work: WorkWithoutIt) -> AppWords {
        switch work {
        case .stops: "Nothing can run until it is back."
        case .waitsOnThisMac:
            "Chats and jobs on this Mac wait. Other work uses the paid model."
        case .goesToAnother:
            "Another model on this Mac does its work until it is back."
        }
    }

    /// How a model that an app of the owner's runs comes back: Lamplighter
    /// starts only its own.
    private func startsAgain(_ app: ModelApp) -> AppWords {
        switch app {
        case .ollama: "Open Ollama to start it."
        case .lmStudio: "Open LM Studio to start it."
        case .llamaCpp: "Start your llama.cpp server again."
        default: "Start it in the app that runs it."
        }
    }

    /// "limited to $1.00 and 400 runs a day", with each limit the trial has.
    private func trialLimits(_ cap: Money?, _ capRuns: Int?) -> AppWords {
        let limits = [cap.map { moneyWords($0) }, capRuns.map { countWords($0) + " runs" }]
            .compactMap(\.self)
        guard !limits.isEmpty else { return "" }
        return ", limited to " + AppWords.joined(limits, separator: " and ") + " a day"
    }

    /// What safe mode's band adds when the status says since when and how
    /// many messages it kept.
    private func keptWords(_ facts: SafeModeFacts, zone: DrawingZone) -> AppWords {
        let kept: AppWords =
            switch facts.keptMessages {
            case 0: "no messages"
            case 1: "1 message"
            default: "\(countWords(facts.keptMessages)) messages"
            }
        return " Since " + clockTime(facts.since.date, in: zone) + " it has kept " + kept + "."
    }
}
