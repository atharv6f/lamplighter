// The street behind the set-up: every line of the drawing is read, the walk ends
// where the still picture is, and each step's scene has what it speaks of.

import Testing

@testable import Core

@Test func aLinesTextIsReadIntoItsSteps() {
    #expect(
        sketchSteps("M1 2h3v-1L0 0z") == [
            .move(SketchPoint(1, 2)), .line(SketchPoint(4, 2)), .line(SketchPoint(4, 1)),
            .line(SketchPoint(0, 0)), .close,
        ])
    #expect(
        sketchSteps("M10 10c1 1 2 2 3 3Q0 0 5-5") == [
            .move(SketchPoint(10, 10)),
            .curve(SketchPoint(13, 13), from: SketchPoint(11, 11), into: SketchPoint(12, 12)),
            .bend(SketchPoint(5, -5), toward: SketchPoint(0, 0)),
        ])
    #expect(sketchSteps("M1 2 A3") == nil)
    #expect(sketchSteps("M1") == nil)
}

@Test func everyShapeOfTheStreetIsDrawn() {
    let art = StreetArt.self
    let shapes: [[StreetShape]] = [
        art.farHouses, art.houses, art.cat, [art.catTail, art.post, art.pane, art.lantern],
        art.legs, art.body, [art.hat, art.arm], art.pole,
    ]
    for (number, shape) in shapes.joined().enumerated() {
        #expect(!shape.steps.isEmpty, "shape \(number)")
    }
}

@Test func theStreetEndsAsItsStillPicture() {
    #expect(StreetMotion(at: StreetMotion.ends) == .still)
    let start = StreetMotion(at: 0)
    #expect(start.manAway == 260 && start.glow == 0 && start.windows == 0)
    // He is in his place, and the lamp is still dark.
    let there = StreetMotion(at: StreetMotion.manIsThere)
    #expect(there.manAway == 0 && there.legSwing == 0 && there.glow == 0)
}

@Test func aFoundModelLightsItsHouseAndTheLamp() {
    let dark = StreetScene.check(litHouse: nil, looked: false)
    #expect(dark.litWindows.isEmpty && !dark.lamps.contains(where: \.isLit) && dark.walksIn)
    let lit = StreetScene.check(litHouse: 1, looked: true)
    #expect(!lit.litWindows.isEmpty && lit.lamps.contains(where: \.isLit) && !lit.walksIn)
    #expect(lit.litWindows.isDisjoint(with: lit.darkWindows))
}

@Test func eachConnectedAppHasItsLampLit() {
    let scene = StreetScene.apps(lit: [0, 3])
    #expect(scene.lamps.map(\.isLit) == [true, false, false, true, false])
    // The lamps stand where their signs hang.
    for (lamp, post) in zip(scene.lamps, StreetScene.appPosts) {
        #expect(abs(scene.place(SketchPoint(lamp.x, 0)).x - post) < 0.01)
    }
    #expect(StreetScene.allLit.lamps.allSatisfy { $0.isLit })
}
