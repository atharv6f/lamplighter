// The earlier versions of an artifact: what the menu says of each, looking at
// one, and putting it back against what the owner has seen.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let id = ArtifactId(rawValue: "a-00000000000a")
private let zone = DrawingZone(ownerZone: "America/Los_Angeles", orThisMacs: "UTC")
private let now = Date(timeIntervalSince1970: 1_796_854_504)

/// So many minutes before now.
private func at(_ minutes: Double) -> Time { Time(now.addingTimeInterval(-60 * minutes)) }

private func version(
    _ number: Int, by: VersionMaker = .lamplighter, _ work: VersionWork = .changed,
    line: String? = nil, wentBackTo: Time? = nil
) -> ArtifactVersion {
    ArtifactVersion(
        version: number, at: at(Double(10 - number)), by: by, work: work,
        line: line.map { MarkedText(text: $0, source: .model, unseen: [], cut: false) },
        wentBackTo: wentBackTo)
}

/// The versions of an artifact on a link, with a service the test plays.
@MainActor private final class Listed {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd: PipeFarEnd
    private(set) var versions: EarlierVersions!
    /// How often the artifact was asked to be read again.
    private(set) var readAgain = 0
    /// Whether it said so, while it was read.
    private(set) var saidSo = false

    init(_ first: [ArtifactVersion], acts: Bool = true) async {
        farEnd = await rig.link.connect()
        versions = EarlierVersions(
            of: id, loader: rig.link.loader, acts: acts ? rig.runner : nil
        ) { [weak self] in
            self?.readAgain += 1
            self?.saidSo = self?.versions.isComingBack == true
        }
        async let read: Void = rig.link.loader.open(Calls.artifactVersions, versions.read)
        _ = await answer("artifact.versions") { resultLine($0, answered(first)) }
        await read
    }

    func answered(_ versions: [ArtifactVersion]) -> ArtifactVersionsReturns {
        ArtifactVersionsReturns(versions: versions, rowsStay: false, atPos: 1)
    }

    /// Answers the next call, which must be of this method, and gives its
    /// params.
    func answer(_ method: String, _ line: (Int) -> [UInt8]) async -> [String: Json] {
        let call = await sentCall(farEnd)
        #expect(call["method"] == .string(method))
        await farEnd.write(line(callNumber(call)))
        guard case .object(let params) = call["params"] else { return [:] }
        return params
    }

    var rows: [VersionRow] {
        guard case .listed(let rows) = versions.list(now: now, in: zone) else { return [] }
        return rows
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachVersionSaysWhenAndWhatWasDone() async {
    let listed = await Listed([
        version(8, by: .you, .undid), version(7, by: .you, .wentBack, wentBackTo: at(9)),
        version(6, .title), version(5, .look), version(4, by: .you, line: "Bring bread"),
        version(3, line: "Bring cheese"), version(2), version(1, .made),
    ])
    #expect(
        listed.rows.map(\.did.text) == [
            "You undid a change", "You went back to \(clockTime(at(9).date, in: zone))",
            "Lamplighter changed the title", "Lamplighter changed the look", "You changed:",
            "Lamplighter changed:", "Lamplighter changed it", "The first one",
        ])
    #expect(listed.rows.map { $0.line?.text }[4...] == ["Bring bread", "Bring cheese", nil, nil])
    #expect(listed.rows[0].title == "Now")
    #expect(listed.rows[7].title == clockTime(at(9).date, in: zone))
    #expect(listed.rows.map(\.isShown) == [true] + Array(repeating: false, count: 7))
}

@MainActor @Test(.timeLimit(.minutes(1))) func anEarlierVersionIsReadAtItsOwnNumber() async {
    let listed = await Listed([version(3), version(2), version(1, .made)])
    let versions = listed.versions!
    versions.show(listed.rows[1])
    #expect(versions.shown?.tabs.open.read == ArtifactGetParams(artifact: id, version: 2))
    #expect(listed.rows.map(\.isShown) == [false, true, false])
    // The same row again keeps the page that is there.
    let page = versions.shown?.tabs.open
    versions.show(listed.rows[1])
    #expect(versions.shown?.tabs.open === page)
    versions.show(listed.rows[2])
    #expect(versions.shown?.version.version == 1)
    versions.show(listed.rows[0])
    #expect(versions.shown == nil)
}

@MainActor @Test(.timeLimit(.minutes(1))) func usingAVersionPutsItBackAndShowsTheNewest() async {
    let listed = await Listed([version(3), version(2), version(1, .made)])
    let versions = listed.versions!
    versions.show(listed.rows[2])
    async let used: Void = versions.useShown()
    let params = await listed.answer("artifact.go_back") {
        resultLine($0, ArtifactGoBackReturns(version: 4, atPos: 2))
    }
    await used
    #expect(params["artifact"] == .string(id.rawValue))
    #expect(params["to"] == .int(1))
    #expect(params["version"] == .int(3))
    let state = versions.shown?.goingBack?.state
    #expect(state == .done)
    await versions.came(to: .done)
    #expect(versions.shown == nil)
    #expect(listed.readAgain == 1)
    #expect(listed.saidSo && !versions.isComingBack)
}

@MainActor @Test(.timeLimit(.minutes(1))) func whatChangedMeanwhileIsSeenBeforeASecondPress() async
{
    let listed = await Listed([version(2), version(1, .made)])
    let versions = listed.versions!
    versions.show(listed.rows[1])
    async let used: Void = versions.useShown()
    _ = await listed.answer("artifact.go_back") {
        refusalLine($0, madeUpRefusal("changed_since_shown", kind: .conflict))
    }
    await used
    guard case .refused = versions.shown?.goingBack?.state else {
        Issue.record("the refusal is not kept for the page to say")
        return
    }
    async let came: Void = versions.came(to: versions.shown!.goingBack!.state)
    _ = await listed.answer("artifact.versions") {
        resultLine($0, listed.answered([version(3), version(2), version(1, .made)]))
    }
    await came
    // It stays on the screen, and the next press is against the newest.
    #expect(versions.shown?.version.version == 1)
    #expect(listed.rows.count == 3)
    async let again: Void = versions.useShown()
    let params = await listed.answer("artifact.go_back") {
        resultLine($0, ArtifactGoBackReturns(version: 4, atPos: 3))
    }
    await again
    #expect(params["version"] == .int(3))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSourceThatOnlyReadsPutsNothingBack() async {
    let listed = await Listed([version(2), version(1, .made)], acts: false)
    listed.versions.show(listed.rows[1])
    #expect(listed.versions.shown != nil && listed.versions.shown?.goingBack == nil)
    await listed.versions.useShown()
    #expect(await listed.rig.link.nextIsOnlyARead(listed.farEnd))
}

@MainActor @Test(.timeLimit(.minutes(1))) func aListThatCannotBeReadSaysSoAndIsTriedAgain() async {
    let rig = ActRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd = await rig.link.connect()
    let versions = EarlierVersions(of: id, loader: rig.link.loader, acts: nil) {}
    #expect(versions.list(now: now, in: zone) == .reading)
    async let read: Void = rig.link.loader.open(Calls.artifactVersions, versions.read)
    let first = await sentCall(farEnd)
    await farEnd.write(refusalLine(callNumber(first), kind: "internal", reason: "made_up"))
    await read
    #expect(versions.list(now: now, in: zone) == .couldNotRead)
    #expect(versions.use == "Use this version")
    async let again: Void = versions.tryAgain()
    let second = await sentCall(farEnd)
    await farEnd.write(
        resultLine(
            callNumber(second),
            ArtifactVersionsReturns(versions: [version(1, .made)], rowsStay: true, atPos: 1)))
    await again
    #expect(versions.use == "Use this layout")
    guard case .listed(let rows) = versions.list(now: now, in: zone) else {
        Issue.record("the list is not there")
        return
    }
    #expect(rows.map(\.title) == ["Now"])
}
