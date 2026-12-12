// The trial app's frame times: the flag that names their file, and the
// intervals between frames written in milliseconds.

import TestKit
import Testing

@Test func theFrameTimesFlagNamesItsFile() {
    #expect(frameTimesFile(["Trial", "--frame-times", "/tmp/frames.txt"]) == "/tmp/frames.txt")
    #expect(frameTimesFile(["Trial", "--fixture", "Main.json"]) == nil)
    // A flag with nothing after it names no file.
    #expect(frameTimesFile(["Trial", "--frame-times"]) == nil)
}

@Test func eachIntervalIsWrittenInMillisecondsOnALineOfItsOwn() {
    var times = FrameTimes()
    #expect(times.text.isEmpty)
    times.frameShown(at: 10.0)
    // The first frame has nothing before it.
    #expect(times.intervals.isEmpty)
    times.frameShown(at: 10.016_667)
    times.frameShown(at: 10.141_667)
    #expect(times.text == "16.667\n125.000\n")
}
