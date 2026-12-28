// The files an artifact is saved as: read from the service in pieces, or made
// by the app.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let look = ArtifactLook(
    name: "Plain", pageColor: "#ffffff", textColor: "#111111", quietColor: "#777777",
    accentColor: "#3355cc", headingFont: "Avenir Next", textFont: "Georgia", headingSize: 22,
    textSize: 12, spacing: .normal, corners: 6)

private func shown(_ type: ArtifactType) -> ShownArtifact {
    let artifact = Artifact(
        id: ArtifactId(rawValue: "a-00000000000a"), type: type, title: "Food/Fuel", private: false,
        outside: false, version: 5)
    return ShownArtifact(artifact: artifact, version: 4, look: look, parts: [])
}

private func piece(_ text: String, size: Int, next: Int?) -> ArtifactFileReturns {
    ArtifactFileReturns(
        version: 4, name: "Bills.csv", size: size, base64: Data(text.utf8).base64EncodedString(),
        nextOffset: next, atPos: 1)
}

/// Saves a sheet as CSV from a service that answers with these pieces, and
/// gives the file with the offset of each ask.
@MainActor private func saved(_ pieces: [ArtifactFileReturns]) async -> (FileToSave?, [Json?]) {
    let rig = LoaderRig(capabilities: ["link", "sessions", "artifacts"])
    let farEnd = await rig.connect()
    let csv = ArtifactFileKind.fromService(shown(.sheet), loader: rig.loader)[1]
    async let file = csv.make()
    var offsets: [Json?] = []
    for piece in pieces {
        let call = await sentCall(farEnd)
        if case .object(let params) = call["params"] {
            #expect(params["as"] == .string("csv") && params["version"] == .int(4))
            offsets.append(params["offset"])
        }
        await farEnd.write(resultLine(callNumber(call), piece))
    }
    return (await file, offsets)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aLongFileIsJoinedFromItsPieces() async {
    let (file, offsets) = await saved([
        piece("Where,", size: 12, next: 6), piece("Amount", size: 12, next: nil),
    ])
    #expect(file == FileToSave(name: "Bills.csv", data: Data("Where,Amount".utf8)))
    #expect(offsets == [nil, .int(6)])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aFileThatDoesNotFitTogetherIsNotSaved() async {
    for broken in [
        // It ends early, and it goes on from another place than it ended.
        piece("Where,", size: 12, next: nil), piece("Where,", size: 12, next: 3),
        piece("", size: 12, next: 0),
    ] { #expect(await saved([broken]).0 == nil) }
}

@MainActor @Test func aFileTheAppMakesIsNamedAfterTheArtifact() async {
    let artifact = shown(.whiteboard).artifact
    let picture = ArtifactFileKind("Picture", of: artifact, ending: "png") { Data([1]) }
    #expect(await picture.make() == FileToSave(name: "Food Fuel.png", data: Data([1])))
    let none = ArtifactFileKind("Picture", of: artifact, ending: "png") { nil }
    #expect(await none.make() == nil)
    let rig = LoaderRig()
    #expect(ArtifactFileKind.fromService(shown(.slides), loader: rig.loader).count == 1)
    #expect(ArtifactFileKind.fromService(shown(.document), loader: rig.loader).count == 1)
    #expect(ArtifactFileKind.fromService(shown(.whiteboard), loader: rig.loader).isEmpty)
}

@MainActor @Test func onlyAFileThatRunsAPagesScriptComesWithANote() {
    let loader = LoaderRig().loader
    let page = ArtifactFileKind.fromService(shown(.page), loader: loader)
    #expect(page.map(\.note) == [MadePageWords.leavesTheWalls])
    let others = [ArtifactType.document, .sheet, .slides].flatMap {
        ArtifactFileKind.fromService(shown($0), loader: loader)
    }
    #expect(others.count == 4 && others.allSatisfy { $0.note == nil })
}
