@IsTest
private class QuoteRoundingTest {
    @IsTest
    static void roundsToHundreds() {
        Assert.areEqual(1200, QuoteRounding.roundToHundreds(1249));
        Assert.isNull(QuoteRounding.roundToHundreds(null));
    }
}
