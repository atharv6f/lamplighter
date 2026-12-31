// What a chat and one answer took, as the panel beside the chat shows it:
// no cost for work done on this Mac, a sum that leaves a call out says so, and
// each answer opens its own details.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let chat = SessionId(rawValue: "s1")
private let run = RunId(rawValue: "r1")

private func held(_ method: String, _ result: String) throws -> HeldAnswer {
    let answer = try JSONDecoder().decode(Json.self, from: Data(result.utf8))
    return HeldAnswer(method: method, params: [:], answer: .result(answer))
}

private let models = #"""
    {"models": [{"name": "local", "label": "Made-up 35B", "shown_as": "Work",
                 "on_this_mac": true, "priced": false, "thinking": [], "up": true},
                {"name": "made-up-paid", "on_this_mac": false, "priced": true, "thinking": []},
                {"name": "made-up-unpriced", "on_this_mac": false, "priced": false, "thinking": []}],
     "choice": "this_mac_only", "routes": {}, "moved_up": 0, "rev": "v", "at_pos": 1}
    """#

private func totals(_ used: [String], cost: Int = 0, unpriced: Int = 0, waited: Int = 0) -> String {
    let names = used.map { #""\#($0)""# }.joined(separator: ", ")
    return #"""
        {"cost": \#(cost), "unpriced_calls": \#(unpriced), "work_ms": 200000,
         "waited_ms": \#(waited), "models": [\#(names)]}
        """#
}

/// The panel at its place, with the chat's one run held and these answers.
@MainActor private func panel(
    _ place: ChatPanelPlace, _ answers: [HeldAnswer], thinking: String = "null",
    capabilities: [String] = ["link", "sessions", "usage"]
) async throws -> ChatPanel {
    let rig = LoaderRig(capabilities: capabilities)
    _ = await rig.connect()
    rig.store.applyRead(SessionGetReturns(session: try chatRecord(sessionJSON()), atPos: 100))
    _ = rig.store.openTimeline(of: chat)
    let ended = runJSON(
        fields: endedDone + #", "ended_at": "2026-12-09T22:15:45Z", "thinking": "# + thinking)
    rig.store.applyNewestPage(
        SessionTimelineReturns(
            items: [], runs: [try chatRecord(ended)], earlier: nil, atPos: 100), of: chat)
    rig.loader.holdAnswers(answers)
    return chatPanel(place, session: chat, loader: rig.loader)
}

private func answerJSON(
    said: String = "Compare the invoices", totals: String, created: String = "",
    sources: String = "", steps: String = ""
) -> String {
    #"""
    {"said": \#(madeUpWords(said)), "totals": \#(totals), "created": [\#(created)],
     "sources": [\#(sources)], "steps": [\#(steps)], "at_pos": 1}
    """#
}

/// What the answer's panel says of what it took.
@MainActor private func answerUse(
    _ json: String, models list: String? = models, thinking: String = "null"
) async throws -> ChatUse? {
    var answers = [try held("usage.answer", json)]
    if let list { answers.append(try held("model.list", list)) }
    guard case .details(let details) = try await panel(.details(run), answers, thinking: thinking),
        case .shown(let use)? = details.use
    else { return nil }
    return use
}

/// The lines of "Usage" as they read: "Cost $1.20".
private func lines(_ use: ChatUse?) -> [String] {
    use?.figures.map { $0.name.text + " " + $0.value.text } ?? []
}

@MainActor @Test(.timeLimit(.minutes(1))) func workOnThisMacHasNoCostToShow() async throws {
    let here = try await answerUse(answerJSON(totals: totals(["local"])))
    #expect(lines(here) == ["Time 3 min", "Waiting for you None"])
    #expect(here?.models.map(\.name) == [RecordText("Made-up 35B")])
    #expect(here?.models.map(\.onThisMac) == [true])
    #expect(here?.said?.text == "Compare the invoices")

    let paid = try await answerUse(
        answerJSON(totals: totals(["local", "made-up-paid"], cost: 1_200_000, waited: 65_000)))
    #expect(lines(paid) == ["Cost $1.20", "Time 3 min", "Waiting for you 1 min"])
    #expect(paid?.models.map(\.onThisMac) == [true, false])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerSaysHowMuchItsModelThought() async throws {
    let answer = answerJSON(totals: totals(["made-up-paid"]))
    #expect(try await answerUse(answer, thinking: #""deep""#)?.thinking == "Deep")
    // A model with no such choice, and a level this app does not know.
    #expect(try await answerUse(answer)?.thinking == nil)
    #expect(try await answerUse(answer, thinking: #""later""#)?.thinking == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSumThatLeavesACallOutSaysSo() async throws {
    let short = try await answerUse(
        answerJSON(
            totals: totals(["made-up-paid", "made-up-unpriced"], cost: 400_000, unpriced: 1)))
    #expect(lines(short).first == "Cost, at least $0.40")
    // The calls with no price were the model's on this Mac, which cost nothing.
    let whole = try await answerUse(
        answerJSON(totals: totals(["local", "made-up-paid"], cost: 400_000, unpriced: 2)))
    #expect(lines(whole).first == "Cost $0.40")
    // A model that is no longer in the settings is not said to be here.
    let gone = try await answerUse(
        answerJSON(totals: totals(["no-longer-listed"], cost: 400_000, unpriced: 1)))
    #expect(lines(gone).first == "Cost, at least $0.40")
    #expect(gone?.models.map(\.onThisMac) == [false])
}

@MainActor @Test(.timeLimit(.minutes(1))) func noCostIsShownBeforeTheModelsAreKnown()
    async throws
{
    let notYet = try await answerUse(answerJSON(totals: totals(["local"])), models: nil)
    #expect(lines(notYet).first == "Time 3 min")
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatAnAnswerMadeReadAndDidIsSaidInWords()
    async throws
{
    func source(_ label: String, _ name: String, _ count: Int) -> String {
        #"{"label": "\#(label)", "name": \#(madeUpWords(name)), "count": \#(count)}"#
    }
    let use = try await answerUse(
        answerJSON(
            said: "", totals: totals(["local"]),
            created: #"{"artifact": "a-1", "title": \#(madeUpWords("The boats"))}"#,
            sources: [
                source("read_file", "a.txt", 2), source("read_web_page", "made-up.example", 3),
                source("read_web_page", "other.example", 1),
                source("read_email", "Gmail: Personal", 4),
            ].joined(separator: ", "),
            steps: #"""
                {"label": null, "tool": null, "count": 3, "ms": 150000},
                {"label": "read_file", "tool": "read_file", "count": 2, "ms": 400}
                """#))
    #expect(use?.said == nil)
    #expect(use?.created.map(\.artifact) == [ArtifactId(rawValue: "a-1")])
    #expect(use?.created.map(\.title.text) == ["The boats"])
    #expect(
        use?.sources.map { source in
            [source.before?.text, source.name.text, source.after?.text].compactMap { $0 }
        } == [
            ["a.txt"], ["made-up.example", "3 web pages"], ["other.example"],
            ["4 emails", "Gmail: Personal"],
        ])
    #expect(use?.steps.map(\.name) == [.words("Thinking and writing"), .words("Read 2 files")])
    #expect(use?.steps.map(\.time) == ["3 min", "under 1 second"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aChatListsWhatEachAnswerTook() async throws {
    func chatUse(_ used: [String]) async throws -> ChatUse? {
        let answers = #"""
            [{"run": "r2", "at": "2026-12-09T22:15:04Z", "said": \#(madeUpWords("Now the taxes")),
              "cost": 90000, "unpriced_calls": 0, "work_ms": 60000},
             {"run": "r1", "at": "2026-12-09T21:15:04Z", "said": \#(madeUpWords("")),
              "cost": 0, "unpriced_calls": 2, "work_ms": 9000}]
            """#
        let read = try held(
            "usage.chat",
            #"""
            {"created": [], "sources": [], "totals": \#(totals(used, cost: 90_000)), "answers": \#(answers),
             "more": 4, "at_pos": 1}
            """#)
        guard case .chat(let use) = try await panel(.chat, [read, try held("model.list", models)])
        else { return nil }
        return use
    }
    let paid = try await chatUse(["local", "made-up-paid"])
    #expect(paid?.answersCost == true)
    #expect(paid?.answers.map(\.took) == ["$0.09", "$0.00"])
    #expect(paid?.answers.map(\.run.rawValue) == ["r2", "r1"])
    #expect(paid?.answers.map(\.said?.text) == ["Now the taxes", nil])
    #expect(paid?.olderAnswers == 4)
    // A paid model with no price: what is not known is not shown as nothing.
    let short = try await chatUse(["made-up-paid", "made-up-unpriced"])
    #expect(short?.answers.map(\.took) == ["$0.09", "no price"])
    // With no money in it, the list says how long each took.
    let here = try await chatUse(["local"])
    #expect(here?.answersCost == false)
    #expect(here?.answers.map(\.took) == ["1 min", "9 seconds"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func anAnswerIsCountedOnlyWhereTheServiceCounts()
    async throws
{
    func use(_ capabilities: [String]) async throws -> ChatUsePart? {
        guard
            case .details(let details) = try await panel(
                .details(run), [], capabilities: capabilities)
        else { return nil }
        return details.use
    }
    #expect(try await use(["link", "sessions", "usage"]) == .reading)
    #expect(try await use(["link", "sessions"]) == nil)
}

@MainActor @Test func anAnswersDetailsLeadBackToTheChats() {
    let navigation = Navigation(top: .chat(chat))
    navigation.openChatPanel(.chatDetails(chat))
    navigation.openChatPanel(.runDetails(chat, run))
    #expect(navigation.trail.last == .runDetails(chat, run))
    navigation.openChatPanel(.chatDetails(chat))
    #expect(navigation.trail.last == .chatDetails(chat))
    #expect(chatSession(of: .chatDetails(chat)) == chat)
}
