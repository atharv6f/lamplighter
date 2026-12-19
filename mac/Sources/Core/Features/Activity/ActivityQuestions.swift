// The page of past questions, behind the foot of Needs you: every question
// Lamplighter asked, newest first, with whose it was, when, and how it
// ended. The last seven days come first under their own label. It reads
// `question.history` a page at a time.

import Foundation
import LinkRecords
import Words

/// The page's rows, in two groups, from the pages of `question.history`
/// read so far.
public struct ActivityQuestionsState: Sendable, Equatable {
    /// Questions asked since the start of the owner's day six days ago.
    public let thisWeek: [ActivityQuestionRow]
    /// Questions asked before.
    public let earlier: [ActivityQuestionRow]
    /// Whether more is still to read.
    public let more: MorePages
}

/// One past question.
public struct ActivityQuestionRow: Sendable, Equatable, Identifiable {
    /// The question's id.
    public let id: QuestionId
    /// The dot: one the owner did not expect stands out.
    public let mark: ActivityMark
    /// The question's title: the harness's summary, without the lines that
    /// list its arguments.
    public let title: MarkedText
    /// Whose it was: the job's name, or the chat's.
    public let name: ActivityName
    /// When it was asked, after the name: "today", "Monday".
    public let when: AppWords
    /// How it ended, or that it waits.
    public let ending: ShownValue
}

/// The page for what the list has read.
@MainActor public func activityQuestionsState(
    _ list: PagedList<QuestionHistoryReturns>, store: Store, now: Date, zone: DrawingZone
) -> ActivityQuestionsState {
    let start = activityWeekStart(now: now, in: zone)
    let questions = list.pages.flatMap(\.questions)
    let row = { (question: Question) in
        activityQuestionRow(question, names: ActivityNames(store: store), now: now, zone: zone)
    }
    return ActivityQuestionsState(
        thisWeek: questions.filter { $0.at.date >= start }.map(row),
        earlier: questions.filter { $0.at.date < start }.map(row), more: list.more)
}

@MainActor private func activityQuestionRow(
    _ question: Question, names: ActivityNames, now: Date, zone: DrawingZone
) -> ActivityQuestionRow {
    ActivityQuestionRow(
        id: question.id, mark: question.ending == .unexpected ? .needs : .idle,
        title: question.title,
        name: names.title(job: question.job?.job, session: question.session),
        when: activityDayInSentence(question.at.date, now: now, in: zone),
        ending: question.ending.map { QuestionWords.ending.shown($0) }
            ?? .words(ActivityWords.waitingForYou))
}

/// The day of a moment, inside a sentence: "today", "yesterday", "Monday",
/// "last Wednesday", else its date.
func activityDayInSentence(_ moment: Date, now: Date, in zone: DrawingZone) -> AppWords {
    switch activityDaysFromToday(moment, now: now, in: zone) {
    case 0: ActivityWords.todayInSentence
    case -1: ActivityWords.yesterdayInSentence
    case -6 ... -2: activityLongWeekday(moment, in: zone)
    case -13 ... -7: ActivityWords.last + " " + activityLongWeekday(moment, in: zone)
    default: activityDayOfMonth(moment, in: zone)
    }
}
