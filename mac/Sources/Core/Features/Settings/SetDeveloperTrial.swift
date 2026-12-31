// The trial copy's row on the developer settings page: whether a press opens
// it, and why the last press could not.

import Words

/// The trial copy's row, as the trial copy's state makes it.
public enum DeveloperTrialRow: Sendable, Equatable {
    /// A press starts the trial copy and opens it.
    case opens
    /// The trial copy is being started and linked: a press does nothing.
    case opening
    /// The last press could not open it, with why. A press tries again.
    case couldNotOpen(DeveloperTrialProblem)
    /// This shell cannot open a trial copy: it is a trial copy itself, or a
    /// picture of a page.
    case notFromHere

    /// Whether a press on the row starts the trial copy. It does only while
    /// the trial copy is not being opened, so two presses never run
    /// `trial_start` twice.
    public var startsOnPress: Bool {
        switch self {
        case .opens, .couldNotOpen: true
        case .opening, .notFromHere: false
        }
    }
}

/// Why the trial copy could not be opened, as the row says it.
public enum DeveloperTrialProblem: Sendable, Equatable {
    /// `trial_start` did not start it, with why: the command's own message,
    /// or the app's words when it gave none or could not run.
    case didNotStart(StepSaying)
    /// The trial copy's socket is in a folder another account could change.
    case unsafeFolder
    /// The trial copy started and did not answer as a trial copy.
    case didNotLink
}

/// The row for the trial copy's state, which is nil in a shell that cannot
/// open one. Once it is linked the shell is drawn from it, so this page is
/// not on screen; the row then reads as opening.
func developerTrialRow(_ state: TrialState?) -> DeveloperTrialRow {
    switch state {
    case nil: .notFromHere
    case .off: .opens
    case .opening, .linked: .opening
    case .couldNotOpen(let problem): .couldNotOpen(developerTrialProblem(problem))
    }
}

private func developerTrialProblem(_ problem: TrialProblem) -> DeveloperTrialProblem {
    switch problem {
    case .step(.failed(let failure)): .didNotStart(failure.saying)
    case .step(.notRun(let refusal)): .didNotStart(.words(refusal.words))
    case .step(.done), .noSocket, .notLinked: .didNotLink
    case .socketFolder: .unsafeFolder
    }
}
