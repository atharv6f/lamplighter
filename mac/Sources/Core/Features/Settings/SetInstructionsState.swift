// The page of standing instructions as one value: the owner's own words, which
// the model reads in every chat and job.

import LinkRecords
import Words

/// The page of standing instructions.
public enum SetInstructionsState: Sendable, Equatable {
    /// They are on their way.
    case loading
    /// They could not be read.
    case couldNotRead
    /// The words as saved, the draft they were read from, and whether they may
    /// be saved now.
    case shown(text: String, draftHash: Hash, save: MaySend)
}

/// The page from its read, the source's state and what the service offers.
public func setInstructionsState(
    _ read: ReadState<InstructionsGetReturns>, state: WatcherState, facts: LinkFacts?
) -> SetInstructionsState {
    switch read {
    case .notAsked, .loading: .loading
    case .failed: .couldNotRead
    case .loaded(let answer):
        .shown(
            text: answer.text.text, draftHash: answer.draftHash,
            // Words cut to fit the link would lose their end if saved again.
            save: answer.text.cut
                ? .leftOut : state.maySend(Calls.instructionsSave.row, offered: facts))
    }
}

/// What the owner typed, and the saved words they typed it over.
public struct SetInstructionsTyped: Sendable, Equatable {
    /// The words as typed.
    public let text: String
    /// What was saved when they began.
    public let over: String

    /// `text`, typed over what is saved now, or over what was saved when the
    /// typing `after` it began.
    public init(_ text: String, after: SetInstructionsTyped?, saved: String) {
        self.text = text
        over = after?.over ?? saved
    }

    /// Whether other words were saved since they began, which saving these
    /// would take away.
    public func replacesOthers(saved: String) -> Bool {
        saved != over && saved != text
    }
}

/// The page's words.
public enum SetInstructionsWords {
    /// The page's title, and its row in General.
    public static let title: AppWords = "Instructions for every chat"
    /// In the empty field.
    public static let example: AppWords = "Such as: be brief"
    /// The control that saves what was typed.
    public static let save: AppWords = "Save"
    /// Beside it, once other words were saved while the owner typed.
    public static let changedElsewhere: AppWords =
        "These were changed somewhere else while you typed. Saving replaces that."
}
