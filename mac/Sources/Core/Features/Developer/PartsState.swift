// "Swap a part": each connection point the core calls, the part that fills
// it now, and a run of its tests against the owner's own part, which runs on
// the trial copy and says which promise the part breaks.

import LinkRecords
import Words

/// Which connection point, as the page hands it back. Only the core takes
/// the point's name out, for the act's params.
public struct PartsPointKey: Sendable, Hashable {
    let name: String
}

/// The params of a run of a point's tests against the owner's own part, the
/// file the owner picked.
public func partsTestParams(_ point: PartsPointKey, partFile: String) -> SelftestPartParams {
    SelftestPartParams(point: point.name, part: partFile)
}

/// One connection point.
public struct PartsPoint: Sendable, Equatable {
    /// Which point, for its run.
    public let key: PartsPointKey
    /// The point, as the code names its port.
    public let name: RecordText
    /// What its callers can rely on, in short.
    public let line: MarkedText
    /// The part that fills it now.
    public let part: RecordText
    /// "43 tests".
    public let tests: AppWords
    /// The last run of its tests started from this page.
    public let run: DeveloperWork<DeveloperTestRun>
}

/// The points, from the read's answer and the runs started from this page,
/// by point.
@MainActor public func partsPoints(
    _ answer: SelftestPointsReturns, started: [PartsPointKey: LinkOperation], store: Store
) -> [PartsPoint] {
    answer.points.map { point in
        let key = PartsPointKey(name: point.name)
        let work: DeveloperWork<TestRun> = developerWork(started: started[key], store: store)
        return PartsPoint(
            key: key, name: RecordText(point.name, look: .mono), line: point.line,
            part: RecordText(point.part), tests: testsWords(point.tests),
            run: work.developerMapped(developerTestRun))
    }
}

private func testsWords(_ count: Int) -> AppWords {
    countWords(count) + (count == 1 ? " test" : " tests")
}
