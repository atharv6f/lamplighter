// Money, as the app draws it: millionths of a dollar shown as dollars and
// cents. A cost with no price is "no price", never $0.00.

import LinkRecords
import Words

/// Dollars and cents, rounded to the nearest cent, half away from zero:
/// "$0.40". Nil is "no price". A cost above zero that rounds to no cent is
/// "under $0.01", so a priced call never reads as free.
public func moneyWords(_ money: Money?) -> AppWords {
    guard let money else { return "no price" }
    if money > 0, money < 5_000 { return "under $0.01" }
    let cents = (money.magnitude + 5_000) / 10_000
    let sign: AppWords = money < 0 ? "-" : ""
    return sign + "$\(Int(cents / 100)).\(AppWords(Int(cents % 100), digits: 2))"
}

/// A sum that leaves calls with no price out, with their count beside it:
/// "$1.20, and 3 with no price".
public func sumWords(_ sum: Money, unpriced: Int) -> AppWords {
    guard unpriced > 0 else { return moneyWords(sum) }
    return moneyWords(sum) + ", and \(countWords(unpriced)) with no price"
}
