# WFP food-price data for Kenya — data dictionary

- Source: World Food Programme market monitoring, Kenya extract (Humanitarian Data Exchange, CC BY). Prices are collected in markets across the country and published monthly.
- Each row records a date (the 15th of the month), the first-level administrative area, the market, the commodity, the unit, the price type (retail or wholesale), the price flag (actual, aggregate or forecast), the price in Kenyan shillings (KES) and its US-dollar equivalent.
- Only rows with price flag "actual" are observed prices; "aggregate" rows are averages computed by WFP and "forecast" rows are projections.
- The national average of a commodity is the average over all markets with an observation in the period.
- Where a commodity is quoted in several units, the company's database keeps the unit with the most observations, so that one commodity name identifies one series.
