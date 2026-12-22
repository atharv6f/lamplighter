// A length of time in the least room, as a run's details show it: tenths
// under ten seconds, then whole seconds, minutes and hours.

import Testing
import Words

@testable import Core

@Test(arguments: [
    (0.0, "under 0.1 s"), (0.4, "0.4 s"), (3.0, "3 s"), (9.94, "9.9 s"), (9.96, "10 s"),
    (39.4, "39 s"), (59.6, "1 min"), (200.0, "3 min 20 s"), (3_600.0, "1 h"),
    (7_500.0, "2 h 5 min"),
])
func aLengthOfTimeIsSaidInTheLeastRoom(seconds: Double, words: String) {
    #expect(ChatWords.shortTime(seconds: seconds).text == words)
}

@Test(arguments: [
    (0.01, "It took under 0.1 seconds."), (0.6, "It took 0.6 seconds."),
    (1.0, "It took 1 second."), (61.0, "It took 1 minute."),
])
func aStepsTimeIsSaidInASentence(seconds: Double, words: String) {
    #expect(ChatWords.itTook(seconds: seconds).text == words)
}
