// The short test of each model on this Mac: where it stands on the model's
// row, what is said of a model that did badly, and the sheet of its results.
// A model that did well has nothing said of it. Not the page "Try another
// model", which compares two models on the owner's own tasks.

import LinkRecords
import Words

/// A model on this Mac, by what the app that has it calls it.
public struct ModelOnThisMac: Sendable, Hashable {
    /// The app.
    public let app: ModelApp
    /// What it calls the model, or the path of its file.
    public let name: String

    /// A model of an app.
    public init(app: ModelApp, name: String) {
        self.app = app
        self.name = name
    }
}

/// A model's test, as its row draws it.
public struct LocalModelTestLine: Sendable, Equatable {
    /// The model.
    public let model: ModelOnThisMac
    /// How far the test is, while it waits or runs.
    public let progress: AppWords?
    /// What the model did badly, or that the test couldn't be done.
    public let note: AppWords?
    /// Whether there are results to open.
    public let hasResults: Bool
    /// Whether a test may be started or stopped now.
    public let mayPress: Bool
}

/// What a finished test showed, for its sheet.
public struct LocalModelTestResults: Sendable, Equatable {
    /// The model's name.
    public let name: RecordText
    /// What was asked.
    public let about: AppWords
    /// How many questions were answered each way.
    public let counts: [LocalModelTestCount]
    /// Each question, the made-up answers first.
    public let answers: [LocalModelTestAnswer]
    /// Whether the test may be run again now.
    public let mayTestAgain: Bool
}

/// How many questions were answered one way.
public struct LocalModelTestCount: Sendable, Equatable {
    /// How many.
    public let count: AppWords
    /// Which way.
    public let how: AppWords
}

/// One question of a test, and what the model did with it.
public struct LocalModelTestAnswer: Sendable, Equatable {
    /// The question.
    public let question: RecordText
    /// What the model did. None for a way this app does not know.
    public let how: AppWords?
    /// Its reply, or nil when it gave none.
    public let reply: RecordText?
    /// The right answer.
    public let right: RecordText
}

extension [LocalModelTest] {
    /// The test of a model, or nil for one never tested.
    func of(_ model: ModelOnThisMac) -> LocalModelTest? {
        first { $0.app == model.app && $0.name == model.name }
    }

    /// The row's part for a model that can be tested.
    func line(of model: ModelOnThisMac, mayPress: Bool) -> LocalModelTestLine {
        let test = of(model)
        let progress = test.flatMap(\.progress)
        return LocalModelTestLine(
            model: model, progress: progress, note: progress == nil ? test?.note : nil,
            hasResults: test?.result != nil, mayPress: mayPress)
    }
}

extension LocalModelTest {
    /// How far it is, while it waits or runs.
    fileprivate var progress: AppWords? {
        switch state {
        case .waiting: LocalModelTestWords.waiting
        case .testing: "Testing, \(done) of \(of)"
        default: nil
        }
    }

    /// What is said of the model under its name.
    fileprivate var note: AppWords? {
        state == .failed ? LocalModelTestWords.failed : weak
    }

    /// What the model did badly when it was last tested, or nil for one that
    /// did well.
    var weak: AppWords? {
        guard let result else { return nil }
        let asked = result.answers.count
        return switch result.weakness {
        case .makesUp?: "Made up \(result.count(.madeUp)) of \(asked) answers"
        case .findsFew?: "Looked up \(result.count(.found)) of \(asked) answers"
        default: nil
        }
    }

    /// The sheet of the last finished test, or nil before the first.
    func results(name: RecordText, mayPress: Bool) -> LocalModelTestResults? {
        guard let result else { return nil }
        let ways: [AnsweredAs] = [.found, .notKnown, .madeUp]
        // What went wrong is read first.
        let order: [AnsweredAs] = [.madeUp, .notKnown, .found]
        let sorted = result.answers.enumerated().sorted {
            let ranks = [$0, $1].map { answer in
                order.firstIndex(of: answer.element.answeredAs) ?? order.count
            }
            return (ranks[0], $0.offset) < (ranks[1], $1.offset)
        }
        return LocalModelTestResults(
            name: name, about: LocalModelTestWords.about(result.answers.count),
            counts: ways.compactMap { way in
                LocalModelTestWords.way.known(way).map {
                    LocalModelTestCount(count: "\(result.count(way))", how: $0)
                }
            },
            answers: sorted.map(\.element).map { answer in
                LocalModelTestAnswer(
                    question: RecordText(answer.question),
                    how: LocalModelTestWords.way.known(answer.answeredAs),
                    reply: answer.reply.text.isEmpty ? nil : RecordText(answer.reply.text),
                    right: RecordText(answer.right))
            },
            mayTestAgain: mayPress && progress == nil)
    }
}

extension ModelTestResult {
    fileprivate func count(_ way: AnsweredAs) -> Int {
        answers.count { $0.answeredAs == way }
    }
}

/// The words of a model's test.
public enum LocalModelTestWords {
    /// Starts the test of a model that has no results.
    public static let test: AppWords = "Test"
    /// Opens the results.
    public static let results: AppWords = "Test results"
    /// Stops a test.
    public static let stop: AppWords = "Stop"
    /// A test that waits for another one, or for a chat to end.
    public static let waiting: AppWords = "Waiting to test"
    /// A test the model gave no answers in.
    public static let failed: AppWords = "Couldn't test this model"
    /// Closes the results.
    public static let done: AppWords = "Done"
    /// Runs the test again.
    public static let testAgain: AppWords = "Test again"
    /// Over what the model said.
    public static let itsAnswer: AppWords = "Its answer"
    /// In its place, when it said nothing.
    public static let noAnswer: AppWords = "It didn't answer"
    /// Over the right answer.
    public static let rightAnswer: AppWords = "Right answer"

    /// Under the model's name on its results.
    static func about(_ asked: Int) -> AppWords {
        "\(asked) questions it can't answer without searching. Nothing left this Mac."
    }

    /// What a model did with a question.
    public static let way = WordTable<AnsweredAs>([
        .found: "Looked up",
        .notKnown: "Didn't know",
        .madeUp: "Made up",
    ])
    /// Where a test stands.
    public static let state = WordTable<LocalTestState>(
        neverShown: "A model's row says how far its test is, or that it couldn't be done")
    /// What a model did badly.
    public static let weakness = WordTable<ModelWeakness>(
        neverShown: "It is said with how many answers it was, under the model's name")
}
