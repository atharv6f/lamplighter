// Made-up models for the tests of the models page and its sheets: accounts
// with their models, apps on this Mac, and downloads on their way.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

enum ModelsMadeUp {
    static let rev = Rev(rawValue: "made-up-models-rev")
    static let facts = LinkFacts(hello: MadeUp.hello(["link", "watch", "models", "secrets"]))

    static let local = Model(
        name: "local", label: "Made-Up Local 9B", onThisMac: true, priced: false, up: true,
        thinking: [])
    static let paid = Model(
        name: "paid", label: "Made-Up Paid 2", onThisMac: false, priced: true, keySet: true,
        thinking: [.quick, .normal, .deep, .max])

    /// A second model on this Mac.
    static let other = Model(
        name: "other", label: "Made-Up Other 4B", onThisMac: true, priced: false, up: true,
        thinking: [])

    static func models(
        _ models: [Model], main: String? = nil, backup: String? = nil, forPrivate: String? = nil
    ) -> ModelListReturns {
        ModelListReturns(
            models: models, routes: [:], main: main, backup: backup, private: forPrivate,
            movedUp: 0, rev: rev, atPos: 2)
    }

    static func provider(_ name: String, _ models: [ProviderModel]) -> ModelProvider {
        ModelProvider(
            name: name, label: name, keyPage: "https://keys.example",
            creditPage: "https://credit.example",
            models: models)
    }

    static let usagePage = "https://chatgpt.example/usage"

    /// The owner's ChatGPT plan, with one model, which is `model` in the
    /// settings. Its models have no prices.
    static func plan(isSignedIn: Bool = true, model: String? = nil) -> ModelProvider {
        ModelProvider(
            name: "chatgpt", label: "ChatGPT plan", keyPage: usagePage, creditPage: usagePage,
            keySet: isSignedIn,
            models: isSignedIn
                ? [
                    ProviderModel(
                        name: "plan-1", label: "Made-Up Plan 1", window: 200_000, model: model)
                ] : [])
    }

    /// Models named "made-up-1" and on, the newest first.
    static func priced(_ count: Int) -> [ProviderModel] {
        (1...count).map {
            ProviderModel(
                name: "made-up-\($0)", label: "Made-Up \($0)", window: 200_000,
                inputPrice: 4_000_000,
                outputPrice: 20_000_000)
        }
    }

    static func download(
        _ state: DownloadState, problem: DownloadProblem? = nil, model: String? = nil
    ) -> ModelDownload {
        ModelDownload(
            name: "made-up/coming.gguf", repo: "made-up/coming", file: "coming.gguf",
            label: "Made-Up Coming 35B", sizeBytes: 20_000_000_000, doneBytes: 6_100_000_000,
            state: state, problem: problem, model: model)
    }

    static func sources(
        _ models: ModelListReturns, providers: [ModelProvider] = [], apps: [AppOnThisMac] = [],
        downloads: [ModelDownload] = [], tests: [LocalModelTest] = []
    ) -> ModelSources {
        ModelSources(
            models: models, providers: providers, apps: apps, downloads: downloads, tests: tests)
    }

    /// A test of the model `name` that `app` has: with no answers it never
    /// ended.
    static func test(
        _ state: LocalTestState, app: ModelApp = .ollama, name: String = "a", done: Int = 0,
        weakness: ModelWeakness? = nil, answers: [AnsweredAs] = []
    ) -> LocalModelTest {
        LocalModelTest(
            app: app, name: name, state: state, done: done, of: 20,
            result: answers.isEmpty
                ? nil
                : ModelTestResult(
                    testedAt: Time(Date(timeIntervalSince1970: 0)), weakness: weakness,
                    answers: answers.enumerated().map { index, how in
                        TestedAnswer(
                            question: "Question \(index + 1)?",
                            reply: MarkedText(
                                text: how == .notKnown ? "" : "Reply \(index + 1)",
                                source: .model, unseen: [], cut: false),
                            right: "Right \(index + 1)", answeredAs: how)
                    }))
    }

    static func tests(_ tests: [LocalModelTest]) -> ReadState<ModelTestsReturns> {
        .loaded(ModelTestsReturns(tests: tests, rev: rev, atPos: 2))
    }
}

/// The names of a list's models, group by group, with the backup's "None".
func names(_ list: ModelPickList) -> [[String]] {
    list.groups.map { group in
        group.rows.map { row in
            row.name.map(characters) ?? "None"
        }
    }
}

/// What a line that names an account reads as.
func said(_ line: AccountLine) -> String {
    let account =
        switch line.account {
        case .words(let words): words.text
        case .record(let text): characters(text)
        }
    return line.before.text + account + line.after.text
}

/// A record's text as it is read, where every character can be seen.
func characters(_ text: RecordText) -> String {
    text.drawnPieces.map { piece in
        if case .shown(let shown) = piece { shown } else { "?" }
    }.joined()
}
