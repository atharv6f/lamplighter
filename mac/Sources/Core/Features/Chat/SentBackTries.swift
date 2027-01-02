// Which tries of a run left nothing for the owner to know. The service turns
// some first tries down with what to do instead: how such a thing is written, or
// that the owner should be asked something first. When the model then does so, the
// try was only on the way, and a cross beside it would look like a failure.

import LinkRecords
import Words

/// Of these steps, the tries that were sent back and need no word. A try whose
/// run never came through stays, since the thing was not done. What the model
/// wrote before one goes with it, unless it stands in the talk: it only says what
/// it was about to try.
/// `isOver` says whether a run has ended: before that, it may still come.
func sentBackOnTheWay(_ steps: [StepItem], isOver: (RunId) -> Bool) -> Set<ItemId> {
    /// What each run came through with after the step looked at.
    var cameThrough: [RunId: Set<TriedWork>] = [:]
    var onTheWay: Set<ItemId> = []
    for step in steps.reversed() {
        guard let work = TriedWork(label: step.label) else { continue }
        let later = cameThrough[step.run] ?? []
        if wasSentBack(step) {
            if later.isDisjoint(with: work.madeGoodBy), work != .question, isOver(step.run) {
                continue
            }
            onTheWay.insert(step.id)
        } else if didHappen(step.state) || wasPutToTheOwner(step) || step.state == .running {
            cameThrough[step.run, default: []].insert(work)
        }
    }
    return onTheWay
}

/// Whether the call was turned down before the owner was asked about it. One
/// that failed after their yes is always said: they expect it to be done. So is
/// one whose row has a note for them, which stands nowhere else.
private func wasSentBack(_ step: StepItem) -> Bool {
    step.state == .failed && step.decision != .ask && !step.flagged
        && step.leftOut?.isEmpty != false
}

/// Whether the owner was asked about the step, so its own card or line says the
/// rest, also after a No.
private func wasPutToTheOwner(_ step: StepItem) -> Bool {
    step.state == .asking || step.decision == .ask && step.state != .failed
}

/// The work whose first tries the service sends back with what to do instead.
private enum TriedWork: Hashable {
    /// Making or changing an artifact.
    case artifact
    /// Setting up or changing a job or a check. One is often turned down with
    /// the name of the other.
    case job
    /// Asking the owner something. One that was turned down never reached them,
    /// and the run went on without it.
    case question

    init?(label: String) {
        switch label {
        case "asked_you": self = .question
        case "proposed_job", "changed_job", "set_up_check", "changed_check": self = .job
        case _ where StepWords.changesAnArtifact(label): self = .artifact
        default: return nil
        }
    }

    /// What has to come later for a try to have been on the way. A set-up is
    /// often sent back to ask the owner something first.
    var madeGoodBy: Set<TriedWork> {
        self == .job ? [.job, .question] : [self]
    }
}
