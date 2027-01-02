// The looks an artifact is offered: the menu's words, giving it one of them,
// and the start of a message that asks for another.

import LinkRecords
import Observation
import Words

/// The words of the "Look" menu.
public enum LookWords {
    /// The button and the menu.
    public static let look: AppWords = "Look"
    /// The entry that asks for a look in the owner's own words.
    public static let describe: AppWords = "Describe one"

    /// The offered looks with their names, in the menu's order.
    public static let offered: [(look: OfferedLook, name: AppWords)] = [
        (.plain, "Plain"), (.letter, "Letter"), (.report, "Report"),
    ]

    /// How a message that asks for another look starts. The owner ends it. A
    /// title that may hold words from outside this Mac stays out, since the
    /// message reads as the owner's own. So does one of an artifact
    /// kept on this Mac, since the chat beside it may be on another model.
    public static func start(for artifact: Artifact) -> String {
        let name =
            artifact.outside || artifact.keptHere ? artifact.id.rawValue : "“\(artifact.title)”"
        return "Give \(name) this look: "
    }
}

/// The owner's press on one of the offered looks.
@MainActor @Observable public final class LookChange {
    /// Why the last one pressed isn't there. Nil when it is.
    public private(set) var problem: RecordText?
    /// Whether one is on its way. They go one at a time.
    @ObservationIgnored private var isBusy = false
    @ObservationIgnored private let acts: ActRunner

    /// Looks given through `acts`.
    public init(acts: ActRunner) {
        self.acts = acts
    }

    /// The menu opened anew.
    public func startAgain() {
        problem = nil
    }

    /// Gives an artifact one of the looks, and says whether it has it now.
    public func give(_ look: OfferedLook, to shown: ShownArtifact) async -> Bool {
        guard !isBusy else { return false }
        isBusy = true
        defer { isBusy = false }
        problem = nil
        let control = acts.control(for: Calls.artifactLook)
        await control.press(
            ArtifactLookParams(artifact: shown.artifact.id, version: shown.version, look: look))
        if case .done = control.state { return true }
        problem = RecordText(ArtifactWords.whyNotSaved(control.state))
        return false
    }
}
