System.schedule('Soak Nightly', '0 0 3 * * ?', new SoakNightly());
System.schedule('Soak Hourly', '0 15 * * * ?', new SoakNightly());
