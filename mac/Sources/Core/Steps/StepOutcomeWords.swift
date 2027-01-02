// What the app says when a step did not do its work. A failed step shows the
// message its result gave, as text the app did not write, or the app's own
// words for how the program ended when it gave none. A step that did not
// run says why in the app's own words. Every page that runs a step uses
// these, so a step says the same wherever it is pressed.

import Ports
import Words

/// What a step that did not do its work says.
public enum StepSaying: Sendable, Equatable {
    /// The message the step's result gave, which the app did not write.
    case message(RecordText)
    /// The app's own words.
    case words(AppWords)
}

extension StepOutcome {
    /// What the step says, or nil when it did its work.
    public var saying: StepSaying? {
        switch self {
        case .done: nil
        case .failed(let failure): failure.saying
        case .notRun(let refusal): .words(refusal.words)
        }
    }
}

extension StepFailure {
    /// The result's message, or the app's words for the ending.
    public var saying: StepSaying {
        if let message { return .message(RecordText(message)) }
        switch reason {
        case StepReason.tookTooLong: return .words("It took too long and was stopped.")
        case StepReason.badOutput: return .words("It gave an answer this app cannot read.")
        case StepReason.turnedOff: return .words(InstalledServiceWords.turnedOff)
        case StepReason.macDidNotStart: return .words(InstalledServiceWords.didNotStart)
        case StepReason.macDidNotStop: return .words(InstalledServiceWords.didNotStop)
        case StepReason.cannotCheckOwner: return .words(UninstallWords.cannotCheckOwner)
        case StepReason.notInTrash: return .words(UninstallWords.notInTrash)
        default: return .words(endingWords)
        }
    }

    /// How the program ended, for a failure that gave no message.
    private var endingWords: AppWords {
        switch ending {
        case .exited(code: 0): "It failed and did not say why."
        case .exited(let code): "It ended with exit code \(code)."
        case .signalled(let signal): "It was ended by signal \(signal)."
        case .tookTooLong: "It took too long and was stopped."
        case .stopped: "It was stopped."
        case .couldNotStart: "It could not be started."
        }
    }
}

extension StepRefusal {
    /// Why nothing ran, in the app's own words. A fault of the app's own
    /// says only that it did not work, as an act's fault does.
    public var words: AppWords {
        switch self {
        case .notFromThisSource, .otherForm, .secretDoesNotFit: "This did not work."
        case .argumentDoesNotFit: "This name cannot be passed to a command"
        case .noHomeFolder: "Your home folder could not be read, so nothing was run."
        case .couldNotStart: "The command could not be started."
        case .unsafeCommand(let problem): problem.words
        }
    }
}

extension PathProblem {
    /// Which check the command failed, so the owner can see what to fix.
    public var words: AppWords {
        switch self {
        case .commandMissing: "Nothing is at the command's path, so nothing was run."
        case .commandNotAFile: "The command is not a plain file, so nothing was run."
        case .commandNotOwned: "Another account owns the command, so nothing was run."
        case .commandWritable: "Another account may change the command, so nothing was run."
        case .folderNotAFolder:
            "A folder above the command is a link or not a folder, so nothing was run."
        case .folderNotOwned:
            "A folder above the command belongs to another account, so nothing was run."
        case .folderWritable:
            "Another account may change a folder above the command, so nothing was run."
        }
    }
}
