// A job's own times: how the pages show what the jobs file writes, and what
// the form makes of what the owner types.

import Core
import LinkRecords
import Testing
import Words

@Test func aTimeOfTheJobsFileIsShownWithItsHalfOfTheDay() {
    #expect(jobsTimeShown("07:30") == JobsLine("7:30 AM"))
    #expect(jobsTimeShown("00:05") == JobsLine("12:05 AM"))
    #expect(jobsTimeShown("12:00") == JobsLine("12:00 PM"))
    // What is no time is the file's own text, never words of the app.
    for odd in ["25:99", "7:30", ""] {
        #expect(jobsTimeShown(odd) == JobsLine([.record(RecordText(odd))]))
    }
}

@Test func aJobThatRunsOnceSaysItsDayWithItsYear() {
    #expect(
        jobsFormWhen(.once("2026-12-20 09:00")) == JobsLine("Once, on ")
            + JobsLine("Dec 20, 2026 at 9:00 AM"))
    for odd in ["2026-13-20 09:00", "2026-12-20", "2026-12-20 9:00", "soon"] {
        #expect(jobsFormWhen(.once(odd)).pieces.last == .record(RecordText(odd)))
    }
}

@Test func aTypedTimeBecomesTheOneTheServiceReads() {
    let typed = [
        "7:30 AM": "07:30", "7:30am": "07:30", "7:30 a.m.": "07:30", "07:30": "07:30",
        "7:30": "07:30", "7 PM": "19:00", "11:59 PM": "23:59", "19:00": "19:00",
        "12:00 AM": "00:00", "12:15 PM": "12:15", "12 pm": "12:00", " 9:05 PM ": "21:05",
    ]
    for (words, time) in typed { #expect(jobsTimeTyped(words) == time, "\(words)") }
    for odd in [
        "", "7", "am", "13:00 PM", "0:30 AM", "7:3", "25:99", "7:60 PM", "noon", "7:30 AM PM",
    ] {
        #expect(jobsTimeTyped(odd) == nil, "\(odd)")
    }
}
