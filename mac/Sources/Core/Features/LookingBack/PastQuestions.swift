// The page of past questions, opened from the permissions: every question
// Lamplighter asked, newest first, with whose it was, when, and how it
// ended. The last seven days come first under their own label. It reads
// `question.history` a page at a time.

import Foundation
import LinkRecords
import Words

/// The page's rows, in two groups, from the pages of `question.history`
/// read so far.
public struct PastQuestions: Sendable, Equatable {
    /// Questions asked since the start of the owner's day six days ago.
    public let thisWeek: [PastQuestionRow]
    /// Questions asked before.
    public let earlier: [PastQuestionRow]
    /// Whether more is still to read.
    public let more: MorePages
}

/// One past question.
public struct PastQuestionRow: Sendable, Equatable, Identifiable {
    /// The question's id.
    public let id: QuestionId
    /// Whether the owner said they did not expect it, which its dot marks.
    public let unexpected: Bool
    /// The question's heading.
    public let title: QuestionHeading
    /// Whose it was: the job's name, or the chat's.
    public let name: SubjectName
    /// When it was asked, after the name: "today", "Monday".
    public let when: AppWords
    /// How it ended, or that it waits.
    public let ending: ShownValue
}

/// The page for what the list has read.
@MainActor public func pastQuestions(
    _ list: PagedList<QuestionHistoryReturns>, store: Store, now: Date, zone: DrawingZone
) -> PastQuestions {
    let start = lastSevenDaysStart(now: now, in: zone)
    let questions = list.pages.flatMap(\.questions)
    let row = { (question: Question) in
        pastQuestionRow(question, names: SubjectNames(store: store), now: now, zone: zone)
    }
    return PastQuestions(
        thisWeek: questions.filter { $0.at.date >= start }.map(row),
        earlier: questions.filter { $0.at.date < start }.map(row), more: list.more)
}

@MainActor private func pastQuestionRow(
    _ question: Question, names: SubjectNames, now: Date, zone: DrawingZone
) -> PastQuestionRow {
    PastQuestionRow(
        id: question.id, unexpected: question.ending == .unexpected,
        title: question.heading,
        name: names.title(job: question.job?.job, session: question.session),
        when: dayInSentence(question.at.date, now: now, in: zone),
        ending: question.ending.map { QuestionWords.ending.shown($0) }
            ?? .words(LookingBackWords.waitingForYou))
}

/// The day of a moment, inside a sentence: "today", "yesterday", "Monday",
/// "last Wednesday", else its date.
func dayInSentence(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    switch daysFromToday(moment, now: now, in: zone) {
    case 0: LookingBackWords.todayInSentence
    case -1: LookingBackWords.yesterdayInSentence
    case -6 ... -2: longWeekday(moment, in: zone)
    case -13 ... -7: LookingBackWords.last + " " + longWeekday(moment, in: zone)
    default: dayAndMonth(moment, in: zone)
    }
}
