// The round arrow over a sheet, or over a page that keeps its rows in one: it
// makes the look-ups that a job's run filled the sheet with once more.

import Foundation
import LinkRecords
import Observation
import Words

/// The act behind the round arrow.
public typealias UpdateNowControl = ActControl<ArtifactUpdateNowParams, ArtifactUpdateNowReturns>

/// The round arrow over one artifact, while it is open.
@MainActor @Observable public final class UpdateNow {
    /// The read of when it was last looked up, which the panel holds.
    public let read: ArtifactLookUpParams
    /// Looks it up again. Nil on a source that only reads.
    public let control: UpdateNowControl?
    @ObservationIgnored private let loader: ReadLoader

    /// The arrow over an artifact of a source.
    public init(of artifact: ArtifactId, loader: ReadLoader, acts: ActRunner?) {
        read = ArtifactLookUpParams(artifact: artifact)
        control = acts?.control(for: Calls.artifactUpdateNow)
        self.loader = loader
    }

    /// Whether an artifact of this type can have rows that a run looked up.
    public static func isFor(_ type: ArtifactType) -> Bool { type == .sheet || type == .page }

    /// What the arrow says it does, with when that was done last. Nil while
    /// there is no arrow: no run filled it with a look-up, or nothing can be
    /// sent from here.
    public func tip(now: Date, in zone: DrawingZone) -> AppWords? {
        guard control != nil,
            let last = loader.newestAnswer(Calls.artifactLookUp, read)?.lookedAt
        else { return nil }
        return UpdateNowWords.tip(last.date, now: now, in: zone)
    }

    /// Whether it can be pressed: nothing is on its way or waits to be told
    /// what to do.
    public var canPress: Bool { control?.state.isAtAnEnd == true }

    /// The line under the arrow's bar, once it was pressed. What went wrong
    /// has lines of its own.
    public var line: AppWords? {
        switch control?.state {
        case .sending: UpdateNowWords.updating
        case .done:
            control?.result?.changed == false
                ? UpdateNowWords.nothingNew : UpdateNowWords.updated
        default: nil
        }
    }

    /// The owner pressed the arrow.
    public func press() async {
        await control?.press(ArtifactUpdateNowParams(artifact: read.artifact))
        // The rows themselves are told of by their own artifact. A look-up
        // that found the same rows changes only when it was made.
        await loader.tryAgain(Calls.artifactLookUp, read)
    }

    /// The panel closed.
    public func leave() { control?.leave() }
}

/// The words of the round arrow.
public enum UpdateNowWords {
    /// The arrow, as VoiceOver says it.
    public static let updateNow: AppWords = "Update now"
    /// It is being looked up.
    static let updating: AppWords = "Updating"
    /// Something changed.
    static let updated: AppWords = "Updated"
    /// The accounts gave what was here already.
    static let nothingNew: AppWords = "Nothing new"
    /// The arrow's tooltip.
    static func tip(_ last: Date, now: Date, in zone: DrawingZone) -> AppWords {
        updateNow + ". Last updated " + nearMoment(last, now: now, in: zone) + "."
    }
}
