# WFP Food Prices for Viet Nam — data dictionary (internal summary)

- Source: World Food Programme Vulnerability Analysis and Mapping (VAM) price database, published on the Humanitarian Data Exchange (HDX) under a Creative Commons Attribution licence.
- Frequency: monthly observations, dated on the 15th of each month; coverage from 2008 for the earliest markets.
- Price type: "Retail" prices are collected at consumer markets; "Wholesale" prices are collected from traders and are typically lower than retail for the same commodity and month.
- Price flag: "actual" means an observed price; "aggregate" means a value aggregated by WFP; "forecast" means an imputed value and must not be treated as observed.
- Currency: prices are reported in Vietnamese dong (VND); the column usdprice converts the price with the monthly official exchange rate.
- Units: most commodities are priced per kilogram (KG); vegetable oil is priced per litre (L); eggs are priced per 10 pieces.
- The region attribute in the database is derived from the province (admin1): the 13 provinces of the Mekong Delta are labelled "Mekong Delta"; Ha Noi, Ho Chi Minh City, Hai Phong and Da Nang are labelled "Major city".
