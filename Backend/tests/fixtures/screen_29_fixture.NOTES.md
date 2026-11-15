# screen_29_fixture.csv — notes (V4)

Source: verbatim rows of the 13 screens of doc 4.6 section 3 x 2
factories (FAC01, DJVN1) from
`Backend/app/mes_screens/screen_api_catalog.csv`, in the original row
order, LF line endings. 549 rows, 26 screen x factory pairs. Only the
two changes below were made; everything else (including shared APIs,
POST/DELETE rows and several private APIs per screen) is copied as-is.

## (a) Recovered masked data APIs (fake segment "recovered")

One row per screen x factory (17 rows): the data API that doc 4.6
section 2 calls masked, with every `{x}` segment replaced by the fake
word `recovered`. All other masked APIs stay masked. The one
exception is MM01010201 FAC01 (V4): its `{x}/search` row stays
masked because it takes no date parameter at all, so it cannot rank
as the data API at FAC01 — case #9 answers on
`purchase-order/search` instead.

- MM01010201 `/api/rest/v1/{x}/search` -> `/api/rest/v1/recovered/search`
  (DJVN1 only; FAC01 stays masked, V4)
- MM01010405 `/api/rest/v1/{x}/search` -> `/api/rest/v1/recovered/search`
  (`{x}/detail` stays masked)
- PP02010401 `/api/rest/v1/gi/{x}/search` -> `/api/rest/v1/gi/recovered/search`
- PP02010301 `/api/rest/v1/gr/{x}/search` -> `/api/rest/v1/gr/recovered/search`
- PP01020103 `/api/rest/v1/gr/{x}/search` -> `/api/rest/v1/gr/recovered/search`
  (`gr/{x}/search-v2` stays masked)
- PP02010201 `/api/rest/v1/gi/{x}` -> `/api/rest/v1/gi/recovered`
- PP02020203 `/api/rest/v1/{x}/{x}/search-v2` -> `/api/rest/v1/recovered/recovered/search-v2`
- PP07010101 `/api/rest/v1/{x}/search` -> `/api/rest/v1/recovered/search`
- HR01010101 `/api/rest/v1/{x}/search` -> `/api/rest/v1/recovered/search`

## (b) Fake hang column (UI constants the front end always sends)

Added only for parameters present in that row; 378 rows carry a hang
value. `factoryPks` is a fake PK per factory ("1" FAC01, "2" DJVN1).

- `binDisplay`, `labelDisplay`, `lotNoDisplay`, `supplierDisplay`,
  `stockStatusDisplay` -> `"true"`
- `pageName` -> `"stock-movement"` for `search-adjustment` rows,
  `"detail-stock"` for `detail-stock/search` rows; only when the row
  has >= 10 users (the one exception: PP02010201 FAC01
  `search-adjustment`, 3 users, gets no `pageName`)
- `page` -> `"1"`, `size` -> `"20"`

No hang for `type`, `state`, `sorts` or `factoryCode` (the service
fills `factoryCode` itself). Hang values are fake; they only prove the
allow-list and the fill rule, never a real constant.

## Known fixture facts (from the source rows)

- PP01020101: `productionOrder/search` beats `productionOrder/{x}` by
  119 calls on FAC01+DJVN1 alone (22131 vs 22012) — the thinnest call
  in the table. On all catalog factories `{x}` totals 24463, but it is
  excluded anyway: it is masked and takes no period (planDate only).
- MM01010201 FAC01: the `{x}/search` row has no date parameter at all
  (no `from`/`to`, no `month`, no other date group), so it does not
  rank as the data API at FAC01 (V4): case #9 answers ready on
  `purchase-order/search`, which takes `from`/`to` at FAC01
  (S2 V4; the fixture row stays masked, CAN-S2-TRA-LOI). 
- PP05010101 `search-adjustment`: the most-called date group is
  `expiryDateFrom`/`expiryDateTo` (~89%), not `from`/`to` (~2%), so
  no period is asked (case #5).
- PP05010501: the POST `stock-movement/{x}` (20436 screen-total calls)
  is never chosen, never asked from, and never blocks the GET
  `search-adjustment` (cases #7/#8).
