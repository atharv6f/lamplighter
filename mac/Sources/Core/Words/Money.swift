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

/// A price of a million tokens, with no zeros that say nothing: "$4", "$0.30",
/// "$0.435". One above zero that rounds to nothing is "under $0.001".
public func priceWords(_ price: Money) -> AppWords {
    let thousandths = (price + 500) / 1_000
    if thousandths == 0 { return price > 0 ? "under $0.001" : "$0" }
    let dollars = AppWords(thousandths / 1_000)
    let rest = thousandths % 1_000
    if rest == 0 { return "$\(dollars)" }
    if rest % 10 == 0 { return "$\(dollars).\(AppWords(rest / 10, digits: 2))" }
    return "$\(dollars).\(AppWords(rest, digits: 3))"
}

/// A sum that leaves calls with no price out, with their count beside it:
/// "$1.20, and 3 with no price".
public func sumWords(_ sum: Money, unpriced: Int) -> AppWords {
    guard unpriced > 0 else { return moneyWords(sum) }
    return moneyWords(sum) + ", and \(countWords(unpriced)) with no price"
}
