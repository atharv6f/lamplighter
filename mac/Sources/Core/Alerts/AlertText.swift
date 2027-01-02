// What a notification says: the name of the chat, the job or the account it is
// about, and under it the question, the news or how the answer begins.
//
// macOS keeps these words in its own list, outside Lamplighter's store. So
// each is only the start of a text, on one line, and one that looks as if it
// holds a secret is left out for the kind's own words. An unseen character is
// spelled out as its name, as every copy in the app gives it, so no text can
// pass for another.

import LinkRecords
import Ports
import Words

/// What the notification of one thing says. What a check found is read from `jobs`.
@MainActor func alertText(
    of thing: AlertThing, in store: Store, jobs: [Job]
) -> NotificationText {
    let kind = thing.kind.words.text
    if case .notice(let id) = thing.subject, let key = keyWords(store.notices[id]) {
        return NotificationText(title: key.text, body: nil, whenHidden: kind)
    }
    let said = line(about: thing, in: store, jobs: jobs)
    guard let name = alertName(of: thing, in: store) else {
        return NotificationText(title: kind, body: said, whenHidden: kind)
    }
    return NotificationText(title: name, body: said ?? kind, whenHidden: kind)
}

/// In place of the text of a notification about several things.
let severalWhenHidden: AppWords = "There are things to look at"

/// What one notification about several things says: how many, and whose.
@MainActor func alertText(ofSeveral things: [AlertThing], in store: Store) -> NotificationText {
    var names: [String] = []
    for thing in things {
        let name = alertName(of: thing, in: store) ?? thing.kind.words.text
        if !names.contains(name) { names.append(name) }
    }
    return NotificationText(
        title: (countWords(things.count) + " things to look at").text,
        body: shortened(names.joined(separator: ", "), to: Limits.notificationTextCharacters),
        whenHidden: severalWhenHidden.text)
}

/// The name of what the thing is about. Nil for a chat with none, and for what
/// is about Lamplighter itself, whose kind says it.
@MainActor private func alertName(of thing: AlertThing, in store: Store) -> String? {
    if thing.place == .status { return nil }
    let entry = entry(of: thing, in: store)
    let name: String? =
        switch needsYouName(of: thing.place, account: entry?.account, in: store) {
        case .named(let name): plainText(ofPieces: name.drawnPieces)
        case .firstWords(let words): alertWords(words)
        case .unnamed: nil
        }
    return name.flatMap { oneLine($0, within: Limits.notificationTitleCharacters) }
}

/// The question, the news, or how the answer begins. Nil when nothing is known
/// that may be said here.
@MainActor private func line(about thing: AlertThing, in store: Store, jobs: [Job]) -> String? {
    switch thing.subject {
    case .question(let id):
        return store.openQuestions[id].flatMap { asked($0.heading) }
    case .entry:
        guard let entry = entry(of: thing, in: store) else { return nil }
        if entry.kind == .signInEnding { return NeedsYouWords.signInAgain.text }
        let choice = entry.session.flatMap { store.sessions[$0]?.choice }
        return choice.flatMap { line(alertWords($0.question)) }
    case .run(let id):
        guard let run = store.runs[id] else { return nil }
        switch thing.kind {
        case .jobTrouble: return trouble(run)
        case .jobNews:
            // What only the owner can do comes before what the job did.
            let news = run.jobEnding.map { $0.userMust ?? $0.headline }
            return news.flatMap { line(alertWords($0)) } ?? answerStart(of: run, in: store)
        default: return answerStart(of: run, in: store)
        }
    case .finding(let id):
        let found = jobs.lazy.flatMap { $0.watch?.found ?? [] }.first { $0.id == id }
        return found.flatMap { line(alertWords($0.headline)) }
    case .safeMode, .notice:
        return nil
    }
}

/// The question as its card asks it. What it would touch is left out when it
/// looks as if it holds a secret, as a command can.
private func asked(_ heading: QuestionHeading) -> String? {
    switch heading {
    case .asks(let words, let target):
        guard let target = target.flatMap({ line(alertWords($0)) }) else { return words.text }
        return line(words.text + " " + target)
    case .setsUp(let words):
        return line(
            words.pieces.map { piece in
                switch piece {
                case .words(let words): words.text
                case .record(let text): plainText(ofPieces: text.drawnPieces)
                }
            }.joined())
    case .harness(let title):
        return line(alertWords(title))
    }
}

/// Why a job's run didn't do its work: what it said itself, why it ended, or
/// what its check found.
private func trouble(_ run: Run) -> String? {
    if let said = run.jobEnding, said.ending == .couldNotFinish {
        return line(alertWords(said.headline))
    }
    if let why = run.detail { return line(alertWords(why)) }
    guard let result = runResult(run) else { return nil }
    guard case .evidence(let found)? = result.reason, let saw = line(alertWords(found)) else {
        return result.words.text
    }
    return line(result.words.text + ": " + saw)
}

/// How the run's answer begins, without the marks that format it.
@MainActor private func answerStart(of run: Run, in store: Store) -> String? {
    guard let reply = store.newestReplies[run.session], reply.run == run.id,
        reply.replyKind == .reply
    else { return nil }
    // `answer` leaves out what the run said on its way, and is empty when
    // nothing follows that.
    let whole = reply.answer.flatMap { $0.text.isEmpty ? nil : $0 } ?? reply.text
    let start = asChatText(
        MarkedText(
            text: String(
                String.UnicodeScalarView(
                    whole.text.unicodeScalars.prefix(Limits.notificationReadCharacters))),
            source: whole.source, unseen: whole.unseen, cut: whole.cut))
    guard let blocks = formattedReply(start) else { return line(alertWords(start)) }
    return line(blocks.map(runningWords).joined(separator: " "))
}

/// The words of a block that read well on one line. A heading, code and a
/// table don't.
private func runningWords(_ block: TextBlock) -> String {
    func words(_ line: InlineText) -> String { plainText(ofPieces: line.map(\.piece)) }
    return switch block {
    case .paragraph(let lines), .quote(let lines): lines.map(words).joined(separator: " ")
    case .listItem(_, let marker, let line): plainMarker(marker) + " " + words(line)
    case .heading, .code, .rule, .table: ""
    }
}

/// A key's notice in the app's words.
private func keyWords(_ notice: Notice?) -> AppWords? {
    switch notice?.noticeKind {
    case .keyEnrolled?: "A confirmation key was set up"
    case .keyRemoved?: "A confirmation key was removed"
    default: nil
    }
}

@MainActor private func entry(of thing: AlertThing, in store: Store) -> AttentionEntry? {
    guard case .entry(let id) = thing.subject else { return nil }
    return store.attention.first { $0.id == id }
}

/// A marked text as plain words, led by where it came from when it is not the
/// owner's, the agent's or the app's, as on a row.
private func alertWords(_ text: MarkedText) -> String {
    let words = plainText(ofPieces: pieces(of: asChatText(text)))
    let known: [TextSource] = [.you, .model, .harness]
    return known.contains(text.source) ? words : JobsWords.fromOutside.text + ": " + words
}

/// A text as the line under the title.
private func line(_ text: String) -> String? {
    oneLine(text, within: Limits.notificationTextCharacters)
}

/// The start of a text on one line. Nil when it has no words, or looks as if it
/// holds a secret. More is read than is said, since a cut could leave half a
/// secret that no longer looks like one, but not all of a very long text: the
/// shapes are looked for on the main actor.
private func oneLine(_ text: String, within most: Int) -> String? {
    let words = text.prefix(Limits.notificationReadCharacters)
        .split(whereSeparator: \.isWhitespace).joined(separator: " ")
    guard !words.isEmpty, !looksLikeASecret(words) else { return nil }
    return shortened(words, to: most)
}

/// The text, or its start up to a whole word with "…" after it. One long word
/// is cut where it must be.
private func shortened(_ text: String, to most: Int) -> String {
    guard text.count > most else { return text }
    let start = text.prefix(most)
    return (start.lastIndex(of: " ").map { start[..<$0] } ?? start) + "…"
}
