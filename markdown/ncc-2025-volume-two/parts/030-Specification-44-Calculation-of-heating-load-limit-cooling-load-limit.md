# Specification 44 Calculation of heating load limit, cooling load limit and thermal energy load limit

*NCC 2025 Volume Two - Building Code of Australia Class 1 and 10 buildings › H Class 1 and 10 buildings*

> This specification has been deliberately left blank. Specification 44 of the ABCB Housing Provisions 2025 does not apply in NSW.

## S44C1 Scope

*[XML building applicability: Class 3, Class 5, Class 6, Class 7a, Class 7b, Class 8, Class 9a, Class 9b, Class 9c, Class 10c, Class 1a, Class 1b, Class 10b, Class 10c]*

**(1)** This Specification contains the method of calculating the heating load limit, cooling load limit and thermal energy load limit for compliance with J1P2 and H6P1.

## S44C2 Heating load limit

*[XML building applicability: Class 3, Class 5, Class 6, Class 7a, Class 7b, Class 8, Class 9a, Class 9b, Class 9c, Class 10b, Class 10c]*

**(1)** The heating load limit of a space, measured in MJ/m².annum, is equal to the greater of—

- (a) 4; and
- (b) $((0.0044 × HDH) − 5.9) × F_{H}$, where—
  - (i) $HDH$ = the total annual heating degree hours of the building location; and
  - (ii) $F_{H}$ = the area adjustment factor for the heating load limit, determined in accordance with Table S44C2.

**Table: Area adjustment factors for the heating load limit**

| Total area of habitable rooms (A<sub>H</sub>) | Area adjustment factor (F<sub>H</sub>) |
| --- | --- |
| ≤ 50 m² | 1.37 |
| > 50 m² to ≤ 350 m² | $(5.11 × 10^{− 6})A_{H}^{2} − (3.82 × 10^{− 3})A_{H} + 1.55$ |
| > 350 m² | 0.84 |

> **Note**
>
> Annual total heating degree hours for various locations may be found in Table S45C3a.

## S44C3 Cooling load limit

*[XML building applicability: Class 3, Class 5, Class 6, Class 7a, Class 7b, Class 8, Class 9a, Class 9b, Class 9c, Class 10b, Class 10c]*

**(1)** The cooling load limit of a space, measured in MJ/m².annum, is calculated in accordance with the following formula:

$$CLL = (5.4 + 0.00617 × (CDH + 1.85DGH)) × F_{C}$$

**(2)** In the formula at (1)—

- (a) $CLL$ = the cooling load limit (MJ/m².annum); and
- (b) $CDH$ = the total annual cooling degree hours of the building location; and
- (c) $DGH$ = the total annual dehumidification gram hours of the building location; and
- (d) $F_{C}$ = the area adjustment factor for the cooling load limit, determined in accordance with Table S44C3.

**Table: Area adjustment factors for the cooling load limit**

| Total area of the habitable rooms (A<sub>H</sub>) | Area adjustment factor (F<sub>C</sub>) |
| --- | --- |
| ≤ 50 m² | 1.34 |
| > 50 m² and ≤ 200 m² | $(1.29 × 10^{− 5})A_{H}^{2} − (5.55 × 10^{− 3})A_{H} + 1.58$ |
| > 200 m² and ≤ 1000 m² | $(3.76 × 10^{− 7})A_{H}^{2} − (7.82 × 10^{− 4})A_{H} + 1.12$ |
| > 1000 m² | 0.71 |

> **Note**
>
> Annual total cooling degree hours and dehumidification gram hours for various locations may be found in Table S45C3a.

## S44C4 Thermal energy load limit

*[XML building applicability: Class 3, Class 5, Class 6, Class 7a, Class 7b, Class 8, Class 9a, Class 9b, Class 9c, Class 10b, Class 10c]*

**(1)** The thermal energy load limit of a space, measured in MJ/m².annum, is calculated in accordance with the following formula:

$TLL = \frac{19.3HLL + 22.6CLL − 8.4}{T_{r} + 10.74} − 15$

**(2)** In the formula at (1)—

- (a) $TLL$ = the thermal energy load limit; and
- (b) $HLL$ = the heating load limit; and
- (c) $CLL$ = the cooling load limit; and
- (d) $T_{r}$ = the annual average dailyoutdoor temperature range.
