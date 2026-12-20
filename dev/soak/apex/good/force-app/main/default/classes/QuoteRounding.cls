public with sharing class QuoteRounding {
    public static Decimal roundToHundreds(Decimal amount) {
        return amount == null ? null : (amount / 100).round(System.RoundingMode.HALF_UP) * 100;
    }
}
