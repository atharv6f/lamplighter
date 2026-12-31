// Times in the owner's zone or else this Mac's, money with "no price"
// never shown as zero, and counts and sizes written one way.

import Core
import Foundation
import LinkRecords
import Testing
import Words

/// 2026-12-09 22:15:04 UTC, a made-up moment.
private let moment = Date(timeIntervalSince1970: 1_796_854_504)

@Test func aTimeIsDrawnInTheOwnersZone() {
    let kolkata = DrawingZone(ownerZone: "Asia/Kolkata", orThisMacs: "UTC")
    #expect(clockTime(moment, in: kolkata) == "3:45 AM")
    #expect(dayAndTime(moment, in: kolkata) == "Dec 10, 3:45 AM")
    let newYork = DrawingZone(ownerZone: "America/New_York", orThisMacs: "UTC")
    #expect(clockTime(moment, in: newYork) == "5:15 PM")
    // In July New York is four hours behind, not five.
    #expect(clockTime(moment.addingTimeInterval(-150 * 86_400), in: newYork) == "6:15 PM")
}

@Test func withNoZoneOrAnUnknownOneATimeIsInThisMacsZoneAndNamesNoZone() {
    for zone in [nil, "Mars/Olympus_Mons", ""] {
        let drawing = DrawingZone(ownerZone: zone, orThisMacs: "Asia/Tokyo")
        #expect(drawing.zone.identifier == "Asia/Tokyo")
        #expect(clockTime(moment, in: drawing) == "7:15 AM", "\(zone ?? "nil")")
        #expect(dayAndTime(moment, in: drawing) == "Dec 10, 7:15 AM")
    }
}

@Test func midnightAndNoonAreBothTwelve() {
    let utc = DrawingZone(ownerZone: "UTC", orThisMacs: "UTC")
    let midnight = Date(timeIntervalSince1970: 1_796_860_800)
    #expect(clockTime(midnight, in: utc) == "12:00 AM")
    #expect(clockTimeOrMidnight(midnight, in: utc) == "midnight")
    #expect(clockTime(midnight.addingTimeInterval(12 * 3600), in: utc) == "12:00 PM")
    #expect(clockTime(midnight.addingTimeInterval(13 * 3600 + 300), in: utc) == "1:05 PM")
    #expect(clockTime(midnight.addingTimeInterval(-60), in: utc) == "11:59 PM")
}

@Test func theOwnersDayIsTakenInTheirZone() {
    #expect(
        ownerDay(moment, in: DrawingZone(ownerZone: "Asia/Kolkata", orThisMacs: "UTC"))
            == Day(rawValue: "2026-12-10"))
    #expect(
        ownerDay(moment, in: DrawingZone(ownerZone: nil, orThisMacs: "UTC"))
            == Day(rawValue: "2026-12-09"))
}

@Test func timeLeftIsInMinutesThenSecondsInTheLastMinute() {
    #expect(timeLeft(until: moment.addingTimeInterval(150), now: moment) == "3 min")
    #expect(timeLeft(until: moment.addingTimeInterval(61), now: moment) == "2 min")
    #expect(timeLeft(until: moment.addingTimeInterval(60), now: moment) == "60 s")
    #expect(timeLeft(until: moment.addingTimeInterval(41.2), now: moment) == "42 s")
    #expect(timeLeft(until: moment.addingTimeInterval(-5), now: moment) == "0 s")
}

@Test func moneyIsDollarsAndCentsAndNullIsNoPrice() {
    #expect(moneyWords(nil) == "no price")
    #expect(moneyWords(0) == "$0.00")
    #expect(moneyWords(400_000) == "$0.40")
    #expect(moneyWords(404_999) == "$0.40")
    #expect(moneyWords(405_000) == "$0.41")
    #expect(moneyWords(12_345_678_901) == "$12345.68")
    #expect(moneyWords(4_999) == "under $0.01")
    #expect(moneyWords(5_000) == "$0.01")
    #expect(moneyWords(-1_500_000) == "-$1.50")
}

@Test func aSumSaysHowManyCallsHadNoPrice() {
    #expect(sumWords(1_200_000, unpriced: 0) == "$1.20")
    #expect(sumWords(1_200_000, unpriced: 3) == "$1.20, and 3 with no price")
    #expect(sumWords(0, unpriced: 1_204) == "$0.00, and 1,204 with no price")
}

@Test func countsHaveACommaBetweenThousands() {
    #expect(countWords(0) == "0")
    #expect(countWords(999) == "999")
    #expect(countWords(1_204) == "1,204")
    #expect(countWords(1_000_007) == "1,000,007")
    #expect(countWords(-12_345) == "-12,345")
}

@Test func sizesGoByThousandsToOneDecimal() {
    #expect(sizeWords(bytes: 0) == "0 B")
    #expect(sizeWords(bytes: 999) == "999 B")
    #expect(sizeWords(bytes: 1_000) == "1.0 KB")
    #expect(sizeWords(bytes: 3_249_999) == "3.2 MB")
    #expect(sizeWords(bytes: 3_250_000) == "3.3 MB")
    #expect(sizeWords(bytes: 999_950) == "1.0 MB")
    #expect(sizeWords(bytes: 12_000_000_000_000) == "12.0 TB")
}

@Test func aPriceOfAMillionTokensIsInCentsOrTenthsOfOne() {
    #expect(priceWords(4_000_000) == "$4.00")
    #expect(priceWords(300_000) == "$0.30")
    #expect(priceWords(435_000) == "$0.435")
    #expect(priceWords(15_050_000) == "$15.05")
    #expect(priceWords(40_000) == "$0.04")
    #expect(priceWords(500) == "$0.001")
    #expect(priceWords(499) == "under $0.001")
    #expect(priceWords(0) == "$0.00")
}

@Test(arguments: [
    (1_000_000, "1M"), (1_048_576, "1M"), (1_050_000, "1.05M"), (4_194_304, "4M"),
    (262_144, "256K"), (128_000, "128K"), (131_072, "128K"), (40_960, "40K"),
    (202_752, "198K"), (261_795, "262K"), (1_047_576, "1.05M"), (999_999, "1M"),
    (1_500_000, "1.5M"), (900, "1K"), (400, "400"),
])
func tokensAreCountedInThousandsOrMillions(tokens: Int, words: String) {
    #expect(tokensWords(tokens).text == words)
}

@Test func anAbsurdSizeOfAModelIsStillANumber() {
    // An app can claim anything of a model.
    #expect(modelSizeWords(bytes: .max).text.hasSuffix(" GB"))
    #expect(tokensWords(.max).text.hasSuffix("M"))
}

@Test func aModelsSizeIsInWholeGigabytesOrMegabytes() {
    #expect(modelSizeWords(bytes: 19_600_000_000) == "20 GB")
    #expect(modelSizeWords(bytes: 1_000_000_000) == "1 GB")
    #expect(modelSizeWords(bytes: 640_000_000) == "640 MB")
    #expect(modelSizeWords(bytes: 999_600_000) == "1 GB")
    #expect(modelSizeWords(bytes: 4_000) == "4.0 KB")
}

@Test func aModelsProgressIsNeverTheWholeSizeWhileSomeIsMissing() {
    #expect(modelProgressWords(done: 6_900_000_000, of: 20_000_000_000) == "6 of 20 GB")
    #expect(modelProgressWords(done: 19_400_000_000, of: 19_450_000_000) == "18 of 19 GB")
    #expect(modelProgressWords(done: 20_000_000_000, of: 20_000_000_000) == "20 of 20 GB")
    #expect(
        modelProgressWords(done: 64_000_000, of: 640_000_000) == "64.0 MB of 640.0 MB")
}
