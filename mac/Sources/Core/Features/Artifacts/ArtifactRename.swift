// Renaming the artifact that is open: "Rename" in its three dots turns its
// title into a field, saved with Return.

import Foundation
import LinkRecords
import Observation

/// The rename of one artifact.
@MainActor @Observable public final class ArtifactRename {
    /// What is typed in the field. Nil when the title is shown.
    public var typed: String?
    /// The act that saves it, a new one each time the field opens. None on
    /// the reader, which takes no act.
    public private(set) var act: ActControl<ArtifactRenameParams, ArtifactRenameReturns>?
    @ObservationIgnored private let artifact: ArtifactId
    @ObservationIgnored private let acts: ActRunner?
    /// The title the field opened with. A later one, as from a chat, is not
    /// written over without a word.
    @ObservationIgnored private var before = ""
    /// The title last sent.
    @ObservationIgnored private var sent = ""

    /// The rename of this artifact, with the source's act runner.
    public init(_ artifact: ArtifactId, acts: ActRunner?) {
        self.artifact = artifact
        self.acts = acts
    }

    /// "Rename": the title becomes a field that holds it.
    public func begin(from title: String) {
        guard let acts else { return }
        act = acts.control(for: Calls.artifactRename)
        before = title
        typed = title
    }

    /// Return in the field. No title, or the same one, sends nothing. The
    /// field closes once the title is saved, and one that wasn't stays in it.
    public func save() async {
        guard let act, let title else { return }
        // A title that got no answer gives way to another one. Sent once
        // more it is the same press, which "Try again" is for.
        let givesWay = act.state == .notConfirmed && title != sent
        guard act.state.isAtAnEnd || givesWay else { return }
        guard !title.isEmpty, title != before else { return cancel() }
        if givesWay { act.seeWhatWasSaved() }
        sent = title
        await act.press(ArtifactRenameParams(artifact: artifact, before: before, title: title))
    }

    /// The act came to this state, at once or after "Try again". `readAgain`
    /// reads the artifact again and gives the title it has now.
    public func came(to state: ActState, readAgain: () async -> String?) async {
        let asked = act, saved = sent
        switch state {
        case .done, .ended(.forgotten):
            // Done, or the owner would rather see what was saved. The field
            // goes last, or the old title would be seen for a moment.
            if state == .done { before = saved }
            let now = await readAgain()
            guard asked === act else { return }
            if title == saved { return typed = nil }
            // What was typed on since then is not saved yet, and stays.
            before = now ?? before
        case .refused(let refused) where refused.refusal?.reason == "changed_since_shown":
            // The lines under the field say so. The next Return is then
            // about the title there is now.
            let now = await readAgain()
            guard asked === act else { return }
            before = now ?? before
        default: break
        }
    }

    /// The title in the field, without the spaces around it.
    private var title: String? { typed?.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// Escape in the field, or the artifact was closed: the title stays.
    public func cancel() {
        typed = nil
        act?.leave()
    }
}
