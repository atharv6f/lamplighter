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
            save: state.maySend(Calls.instructionsSave.row, offered: facts))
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
}
