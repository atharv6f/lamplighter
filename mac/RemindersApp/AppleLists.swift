// The owner's lists in Apple's Reminders, through EventKit.

import EventKit
import ReminderDesk

/// The lists that EventKit gives.
struct AppleLists: ReminderLists {
    private let store = EKEventStore()

    func access(until: Date) async -> ReminderAccess {
        switch EKEventStore.authorizationStatus(for: .reminder) {
        case .fullAccess: return .allowed
        case .notDetermined: break
        default: return .refused
        }
        // The Mac's question can't be taken back, so the wait for its answer is
        // left behind when the time is over, and ends with the app.
        let (answers, say) = AsyncStream.makeStream(of: ReminderAccess.self)
        store.requestFullAccessToReminders { granted, _ in
            say.yield(granted ? .allowed : .refused)
        }
        Task {
            try? await Task.sleep(for: .seconds(max(0, until.timeIntervalSinceNow)))
            say.yield(.notAnswered)
        }
        for await answer in answers { return answer }
        return .notAnswered
    }

    func hold(_ mark: URL) async -> Bool {
        await !ids(with: mark, in: store).isEmpty
    }

    func add(_ reminder: NewReminder, mark: URL) async throws {
        let new = EKReminder(eventStore: store)
        new.title = reminder.title
        new.url = mark
        new.calendar = try list(staysHere: reminder.staysHere)
        new.dueDateComponents = reminder.due
        // Without an alarm it is due and never rings.
        if let rings = reminder.rings { new.addAlarm(EKAlarm(absoluteDate: rings)) }
        if let every = reminder.repeats {
            new.addRecurrenceRule(
                EKRecurrenceRule(recurrenceWith: frequency(of: every), interval: 1, end: nil))
        }
        try store.save(new, commit: true)
        // Some accounts may not keep the mark. A reminder that can't be found
        // again can't be undone, so it does not stay. A store of its own reads
        // what was kept, not what this one holds.
        guard await ids(with: mark, in: EKEventStore()).isEmpty else { return }
        try store.remove(new, commit: true)
        throw MarkNotKept()
    }

    func remove(_ mark: URL) async throws -> Bool {
        let found = await ids(with: mark, in: store)
        for id in found {
            guard let reminder = store.calendarItem(withIdentifier: id) as? EKReminder else {
                continue
            }
            try store.remove(reminder, commit: false)
        }
        try store.commit()
        return !found.isEmpty
    }

    /// The list a new reminder goes in: the owner's own choice where it fits.
    private func list(staysHere: Bool) throws -> EKCalendar {
        let usual = store.defaultCalendarForNewReminders()
        let all = [usual].compactMap(\.self) + store.calendars(for: .reminder)
        let open = all.filter(\.allowsContentModifications)
        guard staysHere else {
            guard let first = open.first else { throw ReminderRefused.noList }
            return first
        }
        guard let here = open.first(where: { $0.source?.sourceType == .local }) else {
            throw ReminderRefused.noListHere
        }
        return here
    }

    /// The ids of the reminders with the mark. The reminders themselves may not
    /// leave the call that EventKit hands them to.
    private func ids(with mark: URL, in store: EKEventStore) async -> [String] {
        await withCheckedContinuation { found in
            store.fetchReminders(matching: store.predicateForReminders(in: nil)) { all in
                found.resume(
                    returning: (all ?? []).filter { $0.url == mark }.map(\.calendarItemIdentifier))
            }
        }
    }
}

/// The reminder's account did not keep its mark.
private struct MarkNotKept: Error {}

private func frequency(of every: NewReminder.Repeat) -> EKRecurrenceFrequency {
    switch every {
    case .day: .daily
    case .week: .weekly
    case .month: .monthly
    case .year: .yearly
    }
}
