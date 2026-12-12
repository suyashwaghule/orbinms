# Complete 520-Vendor SNMP MIB & OID Matrix

Full breakdown of all **520** normalized vendor directories in `mibs/vendors/`, sorted by total extracted OIDs.

| # | Vendor | PEN(s) | MIBs | Total OIDs | Read-Only | Read-Write / Create | Not-Accessible | Traps | Mon OIDs | Sources |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | `cisco` | 2, 9, 11, 23, 119 (+42) | 1,775 | 196,736 | 94,286 | 19,168 | 31,422 | 5,597 | 38 | SNMP-MIBs, cisco-mibs, netdisco-mibs, pysnmp-mibs |
| 2 | `metaswitch` | 6368, 7146, 19444 | 1 | 91,722 | 23,610 | 60,192 | 7,906 | 2 | 0 | SNMP-MIBs |
| 3 | `huawei` | 43, 1872, 2011, 29599, 34774 | 669 | 65,506 | 18,483 | 16,074 | 13,928 | 7,001 | 22 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 4 | `nokia` | 23, 637, 868, 6486, 6527 (+2) | 309 | 61,151 | 24,128 | 17,483 | 10,749 | 2,294 | 0 | SNMP-MIBs, pysnmp-mibs |
| 5 | `nortel` | 18, 45, 171, 562, 930 (+6) | 281 | 57,726 | 22,883 | 12,288 | 13,540 | 461 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 6 | `hp` | 11, 16, 23, 110, 232 (+7) | 482 | 51,998 | 19,653 | 10,190 | 7,864 | 3,744 | 50 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 7 | `dlink` | 171, 1038, 1751, 2272 | 272 | 48,419 | 12,302 | 20,950 | 9,315 | 488 | 11 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 8 | `lancom` | 2356 | 10 | 46,582 | 22,889 | 14,191 | 6,868 | 418 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 9 | `ibm` | 1, 2, 334, 4484, 14851 (+2) | 83 | 45,427 | 26,449 | 8,697 | 5,317 | 1,281 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 10 | `alcatel` | 11, 637, 6486, 6527, 7483 | 275 | 38,330 | 13,653 | 10,044 | 7,392 | 2,947 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 11 | `h3c` | 2011, 25506 | 525 | 36,279 | 5,874 | 5,182 | 5,829 | 1,882 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 12 | `juniper` | 2636, 3224, 4874, 8239, 10923 (+1) | 527 | 34,227 | 14,327 | 3,954 | 5,121 | 806 | 8 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 13 | `alaxala` | 21839 | 40 | 32,394 | 20,154 | 2,311 | 7,010 | 823 | 0 | SNMP-MIBs |
| 14 | `dasan` | 6296, 6321 | 84 | 27,781 | 11,283 | 8,035 | 1,902 | 3,373 | 0 | SNMP-MIBs, pysnmp-mibs |
| 15 | `icr-os` | 30140 | 8 | 26,414 | 26,059 | 3 | 0 | 0 | 0 | SNMP-MIBs |
| 16 | `adva` | 9, 629, 2544, 4515, 6926 (+4) | 63 | 23,969 | 11,087 | 6,435 | 4,604 | 889 | 0 | SNMP-MIBs, pysnmp-mibs |
| 17 | `teldat` | 2007 | 181 | 23,498 | 2,043 | 456 | 11,934 | 4,513 | 0 | SNMP-MIBs, pysnmp-mibs |
| 18 | `edgecore` | 52, 259, 21839 | 12 | 22,691 | 4,841 | 8,405 | 7,286 | 507 | 0 | SNMP-MIBs, pysnmp-mibs |
| 19 | `fs` | 52, 13464, 17409, 27975, 40989 (+1) | 78 | 18,241 | 6,719 | 5,499 | 4,770 | 224 | 0 | SNMP-MIBs, pysnmp-mibs |
| 20 | `dell` | 9, 89, 343, 674, 3183 (+6) | 205 | 17,786 | 7,792 | 2,625 | 2,672 | 1,703 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 21 | `enterasys` | 52, 97, 520, 562, 970 (+1) | 231 | 17,727 | 6,369 | 3,758 | 2,375 | 660 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 22 | `3com` | 43, 114, 170, 327, 429 (+2) | 199 | 16,829 | 3,507 | 3,525 | 2,926 | 466 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 23 | `albala` | 10106, 48690 | 1 | 15,505 | 4,546 | 8,094 | 459 | 1,962 | 0 | pysnmp-mibs |
| 24 | `extreme` | 388, 838, 1588, 1916, 1991 (+2) | 117 | 14,990 | 4,919 | 3,665 | 2,226 | 888 | 36 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 25 | `ciena` | 1271, 6141 | 130 | 14,771 | 7,837 | 2,258 | 3,124 | 365 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 26 | `procera` | 15397 | 10 | 14,584 | 8,309 | 0 | 4,629 | 23 | 0 | SNMP-MIBs, pysnmp-mibs |
| 27 | `_unsorted` | 89, 207, 231, 326, 331 (+22) | 48 | 13,241 | 5,046 | 3,435 | 1,556 | 1,485 | 0 | SNMP-MIBs |
| 28 | `asentria` | 3052, 17163 | 13 | 13,231 | 2,776 | 7,065 | 1,080 | 1,362 | 0 | SNMP-MIBs, pysnmp-mibs |
| 29 | `zhone` | 321, 1795, 1887, 3570, 4253 (+7) | 155 | 12,677 | 4,213 | 3,639 | 2,639 | 363 | 0 | SNMP-MIBs, pysnmp-mibs |
| 30 | `audiocodes` | 99, 5003 | 37 | 12,608 | 4,425 | 3,957 | 2,866 | 160 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 31 | `moxa` | 8691 | 28 | 10,477 | 2,709 | 4,975 | 1,257 | 254 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 32 | `apc` | 318, 705, 5528, 52674 | 8 | 10,300 | 4,301 | 2,357 | 918 | 592 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 33 | `f5` | 3375, 12276 | 16 | 9,813 | 7,199 | 173 | 827 | 303 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 34 | `loop-telecom` | 823 | 1 | 8,968 | 4,183 | 2,666 | 1,890 | 4 | 0 | SNMP-MIBs |
| 35 | `informant` | 9600 | 11 | 8,794 | 8,194 | 3 | 490 | 0 | 0 | SNMP-MIBs |
| 36 | `transition` | 868 | 75 | 8,758 | 2,188 | 3,782 | 1,867 | 53 | 0 | SNMP-MIBs, netdisco-mibs |
| 37 | `sophos` | 2604, 21067 | 13 | 8,619 | 1,939 | 3,107 | 2,420 | 20 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 38 | `a10` | 21839, 22610 | 81 | 7,698 | 6,304 | 0 | 691 | 214 | 0 | SNMP-MIBs, pysnmp-mibs |
| 39 | `siemens` | 1887, 4329 | 14 | 7,668 | 2,691 | 2,357 | 1,654 | 446 | 0 | SNMP-MIBs, netdisco-mibs |
| 40 | `fortinet` | 12356, 15983, 123560 | 48 | 7,577 | 3,887 | 576 | 1,227 | 467 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 41 | `computer` | 791 | 11 | 7,536 | 3,105 | 3,393 | 432 | 249 | 0 | SNMP-MIBs |
| 42 | `zyxel` | 890 | 25 | 7,516 | 2,420 | 2,259 | 1,391 | 580 | 0 | SNMP-MIBs, pysnmp-mibs |
| 43 | `cts` | 9304 | 8 | 7,327 | 2,501 | 2,894 | 1,118 | 28 | 0 | SNMP-MIBs |
| 44 | `netgear` | 674, 4413, 4526 | 95 | 7,275 | 1,938 | 3,153 | 1,234 | 128 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 45 | `ciscosb` | 9 | 116 | 6,905 | 2,220 | 2,420 | 1,702 | 139 | 7 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 46 | `cambium` | 161, 1166, 2076, 6404, 17713 (+1) | 21 | 6,853 | 3,297 | 2,137 | 443 | 242 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 47 | `batm` | 674, 738 | 74 | 6,839 | 1,950 | 2,481 | 1,497 | 213 | 0 | SNMP-MIBs |
| 48 | `radware` | 89, 1872 | 11 | 6,816 | 3,296 | 2,184 | 848 | 18 | 0 | SNMP-MIBs, pysnmp-mibs |
| 49 | `bti` | 9600, 18070, 30005, 43906 | 10 | 6,268 | 2,394 | 1,746 | 1,281 | 674 | 0 | SNMP-MIBs, pysnmp-mibs |
| 50 | `calix` | 6066, 6321 | 40 | 6,200 | 2,249 | 1,932 | 1,160 | 211 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 51 | `allied-telesis` | 207, 353 | 83 | 6,116 | 2,641 | 773 | 1,169 | 213 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 52 | `packetlight` | 164, 4515, 45150 | 33 | 5,902 | 2,137 | 1,947 | 908 | 182 | 0 | SNMP-MIBs, pysnmp-mibs |
| 53 | `vsol` | 37950 | 1 | 5,698 | 1,569 | 3,005 | 661 | 1 | 0 | SNMP-MIBs |
| 54 | `osnexus` | 39324 | 1 | 5,632 | 5,312 | 0 | 206 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 55 | `avaya` | 6889 | 15 | 5,550 | 4,042 | 316 | 317 | 336 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 56 | `raisecom` | 8886 | 78 | 5,471 | 1,840 | 1,703 | 1,164 | 299 | 0 | SNMP-MIBs, pysnmp-mibs |
| 57 | `netapp` | 789, 7890 | 2 | 5,447 | 4,503 | 1 | 270 | 127 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 58 | `aruba` | 12028, 14823, 47196 | 67 | 5,148 | 2,051 | 346 | 876 | 687 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 59 | `linksys` | 9, 89, 3955 | 80 | 5,069 | 1,586 | 1,943 | 1,143 | 17 | 0 | SNMP-MIBs, pysnmp-mibs |
| 60 | `ceragon` | 2281 | 5 | 4,769 | 1,998 | 1,533 | 768 | 73 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 61 | `cdata` | 17409, 22764, 33826, 34592 | 31 | 4,684 | 1,208 | 1,680 | 1,360 | 78 | 0 | SNMP-MIBs, pysnmp-mibs |
| 62 | `nti` | 3699 | 5 | 4,428 | 401 | 203 | 202 | 3,389 | 0 | SNMP-MIBs, pysnmp-mibs |
| 63 | `ubiquiti` | 4413, 4526, 10002, 41112 | 59 | 4,364 | 1,545 | 1,468 | 862 | 54 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 64 | `ubiquoss` | 7800 | 58 | 4,179 | 1,237 | 1,345 | 853 | 202 | 0 | SNMP-MIBs, pysnmp-mibs |
| 65 | `citrix` | 3845, 5951 | 5 | 4,124 | 3,354 | 4 | 353 | 236 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 66 | `fujitsu` | 211, 231, 2310 | 18 | 4,070 | 1,712 | 180 | 492 | 1,204 | 0 | SNMP-MIBs, pysnmp-mibs |
| 67 | `dragonwave` | 7262 | 11 | 3,873 | 1,658 | 1,079 | 448 | 275 | 0 | SNMP-MIBs, pysnmp-mibs |
| 68 | `akcp` | 3854 | 2 | 3,794 | 797 | 2,324 | 236 | 363 | 0 | SNMP-MIBs, pysnmp-mibs |
| 69 | `broadsoft` | 6431 | 5 | 3,772 | 1,147 | 1,549 | 590 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 70 | `arris` | 994, 1166, 2696, 4115, 4998 (+1) | 44 | 3,523 | 1,109 | 1,045 | 673 | 151 | 0 | SNMP-MIBs, pysnmp-mibs |
| 71 | `infinera` | 8708, 42229 | 14 | 3,473 | 2,052 | 280 | 386 | 12 | 0 | SNMP-MIBs |
| 72 | `equallogic` | 12740 | 23 | 3,388 | 1,269 | 1,267 | 759 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 73 | `fore` | 326 | 45 | 3,342 | 1,564 | 907 | 582 | 70 | 0 | SNMP-MIBs |
| 74 | `abb` | 53973 | 1 | 3,261 | 1,364 | 0 | 372 | 124 | 0 | SNMP-MIBs |
| 75 | `checkpoint` | 94, 2620, 6983, 14125 | 7 | 3,259 | 2,457 | 3 | 379 | 50 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 76 | `radlan` | 9, 89, 890 | 33 | 3,210 | 939 | 1,257 | 675 | 34 | 0 | SNMP-MIBs, pysnmp-mibs |
| 77 | `oracle` | 111, 9148 | 32 | 3,092 | 1,680 | 3 | 627 | 217 | 0 | SNMP-MIBs, pysnmp-mibs |
| 78 | `omnistar` | 1166 | 17 | 2,865 | 2,265 | 127 | 152 | 304 | 0 | SNMP-MIBs |
| 79 | `liebert` | 476 | 12 | 2,862 | 431 | 263 | 91 | 36 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 80 | `avtech` | 20916 | 14 | 2,832 | 1,856 | 145 | 0 | 203 | 0 | SNMP-MIBs, pysnmp-mibs |
| 81 | `eaton` | 534, 705, 935, 1918 | 13 | 2,812 | 884 | 1,027 | 319 | 268 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 82 | `alvarion` | 710, 2011, 8744, 12394 | 34 | 2,798 | 1,154 | 756 | 320 | 90 | 0 | SNMP-MIBs, pysnmp-mibs |
| 83 | `ruckus` | 25053 | 38 | 2,776 | 1,201 | 369 | 385 | 483 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 84 | `microsens` | 3181 | 36 | 2,748 | 928 | 1,034 | 566 | 116 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 85 | `gude` | 6404, 28507 | 28 | 2,692 | 1,249 | 294 | 314 | 293 | 0 | SNMP-MIBs, pysnmp-mibs |
| 86 | `motorola` | 161, 388 | 4 | 2,674 | 1,204 | 800 | 456 | 28 | 0 | SNMP-MIBs, pysnmp-mibs |
| 87 | `eltek` | 12148, 13858 | 6 | 2,625 | 881 | 683 | 588 | 150 | 0 | SNMP-MIBs, pysnmp-mibs |
| 88 | `vmware` | 6876, 45346, 68760 | 34 | 2,615 | 230 | 0 | 327 | 1,580 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 89 | `rs` | 2566, 19831, 52642 | 21 | 2,611 | 752 | 724 | 611 | 289 | 0 | SNMP-MIBs, pysnmp-mibs |
| 90 | `mrv` | 33, 629 | 39 | 2,585 | 1,342 | 513 | 336 | 192 | 2 | SNMP-MIBs, pysnmp-mibs |
| 91 | `perle` | 11, 1429, 1872, 1966, 3052 (+5) | 2 | 2,502 | 735 | 1,138 | 318 | 247 | 0 | SNMP-MIBs, pysnmp-mibs |
| 92 | `riverbed` | 7146, 17163 | 7 | 2,482 | 1,218 | 0 | 226 | 866 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 93 | `tripplite` | 850 | 4 | 2,451 | 688 | 441 | 244 | 139 | 0 | SNMP-MIBs, pysnmp-mibs |
| 94 | `eltex` | 89, 35265 | 20 | 2,389 | 702 | 546 | 437 | 515 | 0 | SNMP-MIBs, pysnmp-mibs |
| 95 | `tplink` | 11863 | 98 | 2,356 | 626 | 806 | 357 | 34 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 96 | `snr` | 23263, 40418, 43906 | 2 | 2,342 | 601 | 1,017 | 496 | 77 | 0 | SNMP-MIBs, pysnmp-mibs |
| 97 | `force10` | 6027 | 25 | 2,268 | 1,252 | 146 | 426 | 137 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 98 | `hirschmann` | 248 | 16 | 2,220 | 666 | 847 | 377 | 63 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 99 | `xirrus` | 21013 | 1 | 2,219 | 909 | 815 | 240 | 26 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 100 | `terra` | 30631 | 6 | 2,164 | 1,085 | 0 | 0 | 45 | 0 | SNMP-MIBs |
| 101 | `vertiv` | 476, 6302, 13400, 21239 | 7 | 2,127 | 1,471 | 362 | 123 | 128 | 0 | SNMP-MIBs, pysnmp-mibs |
| 102 | `dcn` | 6339, 23263 | 1 | 2,030 | 474 | 932 | 442 | 0 | 0 | SNMP-MIBs |
| 103 | `qtech` | 23263, 27514 | 1 | 2,019 | 465 | 919 | 425 | 0 | 0 | SNMP-MIBs |
| 104 | `tredess` | 23180 | 1 | 2,006 | 681 | 776 | 141 | 170 | 0 | SNMP-MIBs |
| 105 | `adtran` | 664 | 34 | 1,978 | 1,099 | 278 | 197 | 37 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 106 | `ericsson` | 193, 2352, 10923, 18086 | 35 | 1,923 | 1,090 | 248 | 298 | 62 | 0 | SNMP-MIBs, pysnmp-mibs |
| 107 | `geist` | 17373, 21239 | 3 | 1,923 | 849 | 32 | 141 | 881 | 0 | SNMP-MIBs, pysnmp-mibs |
| 108 | `oneaccess` | 1732, 13191 | 36 | 1,887 | 1,001 | 204 | 297 | 38 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 109 | `raritan` | 534, 13742 | 3 | 1,774 | 697 | 340 | 380 | 220 | 0 | SNMP-MIBs, pysnmp-mibs |
| 110 | `radwin` | 4458 | 1 | 1,702 | 748 | 423 | 163 | 234 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 111 | `sun` | 42 | 21 | 1,700 | 1,075 | 119 | 191 | 4 | 0 | SNMP-MIBs |
| 112 | `quanta` | 99, 674, 4413, 4526 | 54 | 1,690 | 668 | 418 | 347 | 12 | 0 | SNMP-MIBs, pysnmp-mibs |
| 113 | `irt` | 6404, 19831 | 14 | 1,677 | 289 | 813 | 36 | 363 | 0 | pysnmp-mibs |
| 114 | `accedian` | 22420 | 15 | 1,659 | 888 | 382 | 209 | 5 | 0 | SNMP-MIBs, pysnmp-mibs |
| 115 | `tailyn` | 5833 | 1 | 1,655 | 470 | 573 | 386 | 65 | 0 | SNMP-MIBs |
| 116 | `redlion` | 1890, 20540, 28381 | 3 | 1,603 | 469 | 507 | 483 | 9 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 117 | `ruijie` | 4881 | 17 | 1,522 | 829 | 122 | 212 | 96 | 0 | SNMP-MIBs, pysnmp-mibs |
| 118 | `paloalto` | 25461 | 7 | 1,514 | 278 | 0 | 354 | 669 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 119 | `arista` | 30065 | 31 | 1,500 | 394 | 7 | 213 | 12 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 120 | `gepower` | 10520 | 1 | 1,481 | 507 | 589 | 57 | 298 | 0 | SNMP-MIBs, pysnmp-mibs |
| 121 | `benu` | 39406 | 21 | 1,466 | 1,005 | 9 | 252 | 62 | 0 | SNMP-MIBs, pysnmp-mibs |
| 122 | `ewc` | 4329 | 4 | 1,395 | 398 | 619 | 212 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 123 | `mcafee` | 1230, 8962, 25597 | 10 | 1,393 | 562 | 497 | 204 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 124 | `advantech` | 10297 | 2 | 1,390 | 479 | 583 | 198 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 125 | `imco` | 2185, 33283, 332830 | 3 | 1,388 | 1,208 | 24 | 27 | 42 | 0 | SNMP-MIBs, pysnmp-mibs |
| 126 | `siae` | 3373 | 36 | 1,379 | 540 | 491 | 239 | 13 | 0 | SNMP-MIBs, pysnmp-mibs |
| 127 | `lenovo` | 11369, 19046 | 7 | 1,337 | 843 | 0 | 120 | 218 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 128 | `brother` | 2435 | 1 | 1,328 | 397 | 553 | 126 | 0 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 129 | `saf` | 7571 | 10 | 1,315 | 964 | 182 | 45 | 5 | 0 | SNMP-MIBs, pysnmp-mibs |
| 130 | `wut` | 5040 | 6 | 1,313 | 112 | 844 | 94 | 86 | 0 | SNMP-MIBs, pysnmp-mibs |
| 131 | `infortrend` | 1714 | 1 | 1,301 | 248 | 5 | 46 | 990 | 0 | SNMP-MIBs |
| 132 | `brocade` | 1588, 1991 | 61 | 1,291 | 472 | 72 | 214 | 23 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 133 | `avocent` | 10418 | 4 | 1,285 | 728 | 217 | 152 | 126 | 0 | SNMP-MIBs, pysnmp-mibs |
| 134 | `cyberpower` | 3808, 38080 | 1 | 1,274 | 548 | 239 | 153 | 221 | 0 | SNMP-MIBs, pysnmp-mibs |
| 135 | `carel` | 9839 | 6 | 1,253 | 645 | 384 | 0 | 172 | 0 | SNMP-MIBs, pysnmp-mibs |
| 136 | `enlogic` | 38446 | 2 | 1,241 | 469 | 248 | 313 | 148 | 0 | SNMP-MIBs, pysnmp-mibs |
| 137 | `4rf` | 14817 | 7 | 1,240 | 719 | 223 | 74 | 69 | 0 | SNMP-MIBs, pysnmp-mibs |
| 138 | `teracom` | 38783 | 6 | 1,200 | 302 | 532 | 39 | 6 | 0 | SNMP-MIBs, pysnmp-mibs |
| 139 | `fibrolan` | 4467 | 22 | 1,185 | 316 | 348 | 172 | 62 | 0 | SNMP-MIBs |
| 140 | `datadomain` | 19746 | 1 | 1,172 | 498 | 1 | 260 | 247 | 0 | SNMP-MIBs, pysnmp-mibs |
| 141 | `netping` | 25728 | 15 | 1,151 | 514 | 186 | 106 | 18 | 0 | SNMP-MIBs, pysnmp-mibs |
| 142 | `pandacom` | 3652 | 7 | 1,145 | 644 | 208 | 226 | 44 | 0 | SNMP-MIBs |
| 143 | `datacom` | 3709 | 5 | 1,102 | 200 | 92 | 193 | 81 | 0 | SNMP-MIBs, pysnmp-mibs |
| 144 | `venturi` | 3382 | 9 | 1,090 | 296 | 365 | 186 | 90 | 0 | SNMP-MIBs |
| 145 | `worldcastsystems` | 6404 | 1 | 1,089 | 348 | 366 | 85 | 59 | 0 | SNMP-MIBs |
| 146 | `chatsworth` | 207, 30932 | 1 | 1,066 | 198 | 650 | 38 | 70 | 0 | SNMP-MIBs |
| 147 | `meinberg` | 5597 | 6 | 1,062 | 394 | 330 | 74 | 125 | 0 | SNMP-MIBs, pysnmp-mibs |
| 148 | `zte` | 3902 | 8 | 1,055 | 408 | 126 | 152 | 103 | 0 | SNMP-MIBs, pysnmp-mibs |
| 149 | `engenius` | 14125 | 4 | 1,054 | 234 | 590 | 120 | 9 | 0 | pysnmp-mibs |
| 150 | `alpha` | 7309, 13742, 26854 | 7 | 1,020 | 420 | 298 | 138 | 21 | 0 | SNMP-MIBs, pysnmp-mibs |
| 151 | `opengear` | 25049, 250490 | 16 | 1,002 | 448 | 1 | 160 | 89 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 152 | `extricom` | 23937 | 1 | 998 | 597 | 225 | 62 | 72 | 0 | SNMP-MIBs, netdisco-mibs |
| 153 | `nutanix` | 41263 | 1 | 993 | 110 | 0 | 21 | 860 | 0 | SNMP-MIBs |
| 154 | `proxim` | 841 | 1 | 989 | 383 | 356 | 134 | 36 | 0 | pysnmp-mibs |
| 155 | `protelevision` | 18086 | 2 | 986 | 277 | 497 | 57 | 97 | 0 | SNMP-MIBs |
| 156 | `zebra` | 683, 10642 | 2 | 985 | 301 | 481 | 30 | 8 | 0 | SNMP-MIBs |
| 157 | `broadcom` | 4413, 4526 | 30 | 970 | 252 | 386 | 218 | 6 | 0 | SNMP-MIBs, pysnmp-mibs |
| 158 | `tranzeo` | 24350, 24575 | 2 | 963 | 95 | 592 | 0 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 159 | `adc` | 2014 | 5 | 943 | 238 | 102 | 92 | 385 | 0 | SNMP-MIBs |
| 160 | `cohesity` | 47421 | 1 | 935 | 487 | 0 | 12 | 418 | 0 | pysnmp-mibs |
| 161 | `dpstelecom` | 2682 | 6 | 931 | 178 | 51 | 41 | 623 | 0 | SNMP-MIBs, pysnmp-mibs |
| 162 | `signamax` | 5205 | 3 | 903 | 271 | 313 | 136 | 61 | 0 | pysnmp-mibs |
| 163 | `netinsight` | 164, 2928, 3699, 48690 | 11 | 898 | 363 | 206 | 100 | 16 | 0 | pysnmp-mibs |
| 164 | `xkl` | 21150 | 1 | 889 | 694 | 1 | 128 | 31 | 0 | SNMP-MIBs |
| 165 | `ateme` | 1166, 27338 | 2 | 888 | 330 | 1 | 0 | 181 | 0 | pysnmp-mibs |
| 166 | `dantel` | 994 | 1 | 876 | 195 | 584 | 70 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 167 | `cyan` | 28533 | 26 | 873 | 610 | 0 | 118 | 84 | 0 | pysnmp-mibs |
| 168 | `rittal` | 2606 | 5 | 861 | 188 | 240 | 92 | 14 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 169 | `parks` | 50224 | 1 | 853 | 309 | 270 | 246 | 0 | 0 | SNMP-MIBs |
| 170 | `lantronix` | 244 | 2 | 843 | 722 | 3 | 41 | 19 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 171 | `netlink` | 173 | 1 | 836 | 340 | 339 | 112 | 0 | 0 | pysnmp-mibs |
| 172 | `grandstream` | 42397 | 6 | 832 | 698 | 0 | 48 | 11 | 0 | SNMP-MIBs |
| 173 | `korenix` | 24062 | 2 | 817 | 195 | 307 | 207 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 174 | `fiberhome` | 207, 231, 1768, 3807, 5875 (+4) | 9 | 801 | 235 | 294 | 174 | 15 | 0 | SNMP-MIBs, pysnmp-mibs |
| 175 | `mellanox` | 33049 | 13 | 780 | 482 | 10 | 111 | 48 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 176 | `gamatronic` | 6050 | 1 | 776 | 233 | 455 | 22 | 41 | 0 | SNMP-MIBs, pysnmp-mibs |
| 177 | `ingrasys` | 2468 | 2 | 756 | 157 | 228 | 64 | 246 | 0 | SNMP-MIBs, pysnmp-mibs |
| 178 | `ipinfusion` | 36673 | 3 | 754 | 459 | 0 | 55 | 227 | 0 | SNMP-MIBs |
| 179 | `ixia` | 32620 | 1 | 752 | 618 | 0 | 87 | 19 | 0 | SNMP-MIBs, pysnmp-mibs |
| 180 | `pfsense` | 2238, 12325 | 14 | 745 | 415 | 149 | 112 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 181 | `bktel` | 7501 | 6 | 728 | 455 | 177 | 52 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 182 | `socomec` | 4555 | 3 | 723 | 276 | 211 | 66 | 104 | 0 | SNMP-MIBs, pysnmp-mibs |
| 183 | `teleste` | 3715, 5591 | 9 | 718 | 271 | 63 | 86 | 204 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 184 | `redline` | 10728, 107280 | 10 | 717 | 232 | 236 | 84 | 26 | 0 | SNMP-MIBs |
| 185 | `delta` | 2254, 20246 | 3 | 712 | 288 | 167 | 88 | 57 | 0 | SNMP-MIBs, pysnmp-mibs |
| 186 | `aten` | 21317 | 6 | 702 | 118 | 410 | 74 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 187 | `bluesocket` | 9967 | 5 | 696 | 17 | 360 | 126 | 39 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 188 | `seh` | 1229 | 1 | 686 | 141 | 435 | 74 | 1 | 0 | SNMP-MIBs |
| 189 | `foundry` | 1588, 1991 | 59 | 679 | 269 | 154 | 131 | 29 | 19 | SNMP-MIBs, netdisco-mibs |
| 190 | `coriant` | 42229 | 1 | 679 | 499 | 41 | 65 | 44 | 0 | pysnmp-mibs |
| 191 | `waystream` | 9303 | 11 | 676 | 254 | 62 | 104 | 13 | 0 | SNMP-MIBs, pysnmp-mibs |
| 192 | `clavister` | 5089 | 3 | 674 | 513 | 0 | 88 | 1 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 193 | `mitel` | 1027 | 28 | 657 | 181 | 169 | 87 | 6 | 0 | SNMP-MIBs, pysnmp-mibs |
| 194 | `teltonika` | 48690 | 5 | 654 | 484 | 1 | 52 | 20 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 195 | `mpb` | 4464 | 1 | 651 | 403 | 168 | 9 | 4 | 0 | SNMP-MIBs |
| 196 | `emerson` | 885, 6302 | 4 | 644 | 394 | 18 | 74 | 82 | 0 | SNMP-MIBs, pysnmp-mibs |
| 197 | `trango` | 5454 | 8 | 636 | 167 | 312 | 17 | 37 | 0 | SNMP-MIBs, pysnmp-mibs |
| 198 | `sagemcom` | 1038 | 14 | 628 | 291 | 208 | 82 | 1 | 0 | SNMP-MIBs |
| 199 | `hpe` | 47196 | 36 | 621 | 254 | 48 | 112 | 12 | 0 | netdisco-mibs |
| 200 | `bdcom` | 3320, 11606 | 15 | 618 | 246 | 205 | 101 | 10 | 0 | SNMP-MIBs, pysnmp-mibs |
| 201 | `endrun` | 13827 | 3 | 614 | 543 | 0 | 0 | 23 | 0 | SNMP-MIBs, pysnmp-mibs |
| 202 | `tait` | 3570 | 10 | 598 | 369 | 0 | 40 | 48 | 0 | SNMP-MIBs, pysnmp-mibs |
| 203 | `mni` | 3323 | 1 | 590 | 249 | 193 | 111 | 8 | 0 | SNMP-MIBs |
| 204 | `watchguard` | 3097 | 12 | 585 | 322 | 0 | 26 | 3 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 205 | `sub10` | 39003 | 1 | 585 | 335 | 122 | 75 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 206 | `saeurope` | 52, 1166, 1482 | 5 | 580 | 104 | 171 | 218 | 2 | 0 | pysnmp-mibs |
| 207 | `net-snmp` | 2021, 8072, 15601 | 20 | 578 | 275 | 56 | 91 | 7 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 208 | `emc` | 1139, 1981, 12124, 19810 | 6 | 574 | 156 | 0 | 44 | 193 | 0 | SNMP-MIBs, pysnmp-mibs |
| 209 | `dkt` | 27304 | 7 | 554 | 240 | 270 | 1 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 210 | `servertech` | 1718 | 2 | 552 | 214 | 140 | 114 | 40 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 211 | `toshiba` | 186 | 2 | 551 | 286 | 120 | 33 | 73 | 0 | SNMP-MIBs, pysnmp-mibs |
| 212 | `stormshield` | 11256 | 24 | 545 | 444 | 0 | 71 | 1 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 213 | `bluecoat` | 3417, 14501 | 19 | 539 | 253 | 4 | 65 | 15 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 214 | `nms` | 3320, 11606 | 14 | 539 | 340 | 51 | 69 | 7 | 0 | SNMP-MIBs, pysnmp-mibs |
| 215 | `mylex` | 1608 | 1 | 534 | 139 | 0 | 18 | 373 | 0 | SNMP-MIBs |
| 216 | `patton` | 1768 | 1 | 523 | 35 | 14 | 10 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 217 | `empire` | 546 | 3 | 522 | 381 | 16 | 58 | 12 | 0 | SNMP-MIBs |
| 218 | `serverscheck` | 17095, 170950 | 1 | 517 | 435 | 3 | 3 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 219 | `mikrotik` | 14988 | 1 | 499 | 367 | 3 | 76 | 2 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 220 | `maipu` | 5651 | 3 | 485 | 146 | 227 | 58 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 221 | `comtech` | 6247 | 7 | 479 | 147 | 164 | 40 | 14 | 0 | SNMP-MIBs |
| 222 | `lsi` | 3582 | 2 | 477 | 357 | 3 | 50 | 31 | 0 | SNMP-MIBs, pysnmp-mibs |
| 223 | `tegile` | 43906 | 1 | 477 | 257 | 0 | 37 | 153 | 0 | SNMP-MIBs, pysnmp-mibs |
| 224 | `rnd` | 89 | 3 | 470 | 127 | 214 | 76 | 6 | 0 | SNMP-MIBs |
| 225 | `pbn` | 11606 | 9 | 469 | 193 | 158 | 0 | 71 | 0 | SNMP-MIBs, pysnmp-mibs |
| 226 | `samsung` | 236 | 8 | 469 | 120 | 93 | 108 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 227 | `eds` | 31440 | 1 | 469 | 229 | 118 | 74 | 0 | 0 | SNMP-MIBs |
| 228 | `racktivity` | 34097 | 1 | 468 | 163 | 230 | 36 | 25 | 0 | pysnmp-mibs |
| 229 | `alcoma` | 12140 | 1 | 466 | 337 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 230 | `baytech` | 4779 | 2 | 462 | 179 | 161 | 46 | 23 | 0 | pysnmp-mibs |
| 231 | `gemds` | 4130 | 12 | 458 | 318 | 2 | 42 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 232 | `supermicro` | 10876, 21317 | 4 | 450 | 332 | 13 | 59 | 20 | 0 | SNMP-MIBs, pysnmp-mibs |
| 233 | `cyclades` | 2925, 10418 | 15 | 449 | 159 | 216 | 45 | 0 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 234 | `proware` | 14752 | 1 | 449 | 301 | 0 | 94 | 27 | 0 | SNMP-MIBs |
| 235 | `asante` | 298 | 2 | 447 | 216 | 96 | 60 | 6 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 236 | `barracuda` | 10704, 20632 | 3 | 443 | 252 | 0 | 128 | 26 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 237 | `jds` | 35873 | 2 | 435 | 227 | 71 | 54 | 4 | 0 | pysnmp-mibs |
| 238 | `ekinops` | 20044 | 3 | 427 | 164 | 159 | 35 | 12 | 0 | SNMP-MIBs, pysnmp-mibs |
| 239 | `endace` | 6574, 18418 | 10 | 417 | 187 | 1 | 71 | 95 | 0 | SNMP-MIBs |
| 240 | `adic` | 3764 | 1 | 417 | 136 | 114 | 42 | 109 | 0 | SNMP-MIBs |
| 241 | `2wcom` | 52, 1166, 4329, 21529 | 3 | 414 | 125 | 121 | 82 | 19 | 0 | pysnmp-mibs |
| 242 | `gwd` | 10072 | 3 | 408 | 125 | 124 | 38 | 96 | 0 | SNMP-MIBs, pysnmp-mibs |
| 243 | `haproxy` | 23263 | 1 | 408 | 336 | 0 | 31 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 244 | `ligowave` | 32750, 32761 | 7 | 403 | 327 | 0 | 26 | 16 | 0 | SNMP-MIBs, pysnmp-mibs |
| 245 | `spectracom` | 18837 | 5 | 401 | 197 | 4 | 78 | 24 | 0 | SNMP-MIBs |
| 246 | `siklu` | 31926 | 2 | 401 | 137 | 122 | 89 | 17 | 0 | SNMP-MIBs, pysnmp-mibs |
| 247 | `westermo` | 16177 | 6 | 400 | 157 | 49 | 79 | 36 | 0 | SNMP-MIBs |
| 248 | `scientific-atlanta` | 1429 | 5 | 395 | 84 | 161 | 98 | 0 | 0 | pysnmp-mibs |
| 249 | `wti` | 2634 | 3 | 386 | 147 | 51 | 39 | 66 | 0 | SNMP-MIBs, pysnmp-mibs |
| 250 | `inovonics` | 42111 | 2 | 386 | 71 | 235 | 6 | 8 | 0 | SNMP-MIBs |
| 251 | `bluecat` | 13315 | 13 | 384 | 155 | 0 | 40 | 18 | 0 | SNMP-MIBs, pysnmp-mibs |
| 252 | `bladeshelter` | 42610 | 1 | 382 | 78 | 141 | 32 | 96 | 0 | SNMP-MIBs, pysnmp-mibs |
| 253 | `etherwan` | 2736 | 1 | 382 | 109 | 142 | 54 | 24 | 0 | netdisco-mibs |
| 254 | `morningstar` | 33333 | 10 | 378 | 309 | 59 | 0 | 0 | 0 | SNMP-MIBs |
| 255 | `azalea` | 23631 | 2 | 375 | 242 | 16 | 28 | 37 | 0 | SNMP-MIBs |
| 256 | `pbi` | 1070 | 4 | 369 | 110 | 173 | 36 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 257 | `digipower` | 17420 | 1 | 369 | 87 | 244 | 0 | 1 | 0 | SNMP-MIBs |
| 258 | `deva` | 35833 | 1 | 362 | 42 | 241 | 0 | 33 | 0 | SNMP-MIBs |
| 259 | `vutlan` | 39052 | 1 | 361 | 159 | 146 | 46 | 1 | 0 | SNMP-MIBs |
| 260 | `corero` | 41036 | 7 | 360 | 287 | 0 | 44 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 261 | `forcepoint` | 1369, 47565 | 5 | 357 | 209 | 0 | 57 | 20 | 0 | SNMP-MIBs, netdisco-mibs |
| 262 | `efficientip` | 2440 | 3 | 357 | 280 | 0 | 13 | 0 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 263 | `aerohive` | 26928 | 6 | 349 | 194 | 0 | 76 | 12 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 264 | `schleifenbauer` | 31034 | 4 | 339 | 130 | 74 | 57 | 15 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 265 | `omnitron` | 7342 | 3 | 337 | 154 | 134 | 29 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 266 | `tiara` | 3174 | 12 | 333 | 120 | 111 | 62 | 7 | 0 | SNMP-MIBs |
| 267 | `aviat` | 2509 | 9 | 330 | 144 | 32 | 65 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 268 | `nateks` | 4249 | 1 | 322 | 127 | 41 | 60 | 6 | 0 | netdisco-mibs |
| 269 | `wisi` | 7465 | 5 | 318 | 73 | 77 | 80 | 22 | 0 | SNMP-MIBs, pysnmp-mibs |
| 270 | `volius` | 34652 | 4 | 318 | 148 | 68 | 38 | 1 | 0 | SNMP-MIBs |
| 271 | `dantherm` | 46651, 466510 | 1 | 317 | 36 | 259 | 4 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 272 | `cern` | 96 | 2 | 316 | 258 | 1 | 19 | 0 | 0 | netdisco-mibs |
| 273 | `senao` | 14125 | 8 | 315 | 72 | 147 | 34 | 10 | 0 | SNMP-MIBs, pysnmp-mibs |
| 274 | `qnap` | 24681 | 1 | 315 | 227 | 0 | 58 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 275 | `jacarta` | 19011 | 2 | 313 | 43 | 173 | 28 | 22 | 0 | SNMP-MIBs, pysnmp-mibs |
| 276 | `openbsd` | 30155 | 7 | 312 | 251 | 0 | 31 | 0 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 277 | `microchip` | 17095, 170950 | 1 | 312 | 263 | 3 | 3 | 2 | 0 | SNMP-MIBs |
| 278 | `infoblox` | 32, 7779, 9999 | 8 | 311 | 149 | 0 | 33 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 279 | `exalt` | 15397, 25651 | 8 | 310 | 92 | 115 | 36 | 22 | 0 | SNMP-MIBs, pysnmp-mibs |
| 280 | `hillstone` | 28557 | 15 | 309 | 214 | 0 | 6 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 281 | `arraynetworks` | 7564 | 1 | 306 | 243 | 0 | 26 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 282 | `genie` | 9926 | 2 | 305 | 57 | 0 | 87 | 59 | 0 | SNMP-MIBs |
| 283 | `panduit` | 19536 | 1 | 304 | 118 | 106 | 52 | 5 | 0 | SNMP-MIBs, pysnmp-mibs |
| 284 | `riedo` | 21695, 55108 | 3 | 299 | 211 | 3 | 44 | 20 | 0 | SNMP-MIBs |
| 285 | `comtrol` | 2882 | 1 | 296 | 81 | 103 | 68 | 0 | 0 | SNMP-MIBs |
| 286 | `packeteer` | 2334 | 1 | 294 | 203 | 4 | 24 | 13 | 0 | SNMP-MIBs |
| 287 | `powerwalker` | 935 | 1 | 293 | 86 | 52 | 33 | 106 | 0 | SNMP-MIBs, pysnmp-mibs |
| 288 | `arbor` | 9694 | 4 | 292 | 44 | 0 | 104 | 123 | 0 | SNMP-MIBs, pysnmp-mibs |
| 289 | `pulsesecure` | 12532 | 2 | 292 | 55 | 0 | 52 | 40 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 290 | `fireeye` | 25597 | 1 | 292 | 124 | 0 | 79 | 32 | 0 | pysnmp-mibs |
| 291 | `riello` | 5491 | 5 | 289 | 193 | 17 | 15 | 17 | 0 | SNMP-MIBs, pysnmp-mibs |
| 292 | `deltanet` | 35616 | 4 | 289 | 91 | 103 | 20 | 44 | 0 | SNMP-MIBs |
| 293 | `pegasus` | 6368 | 3 | 287 | 106 | 108 | 60 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 294 | `iqnos` | 21296 | 7 | 285 | 184 | 22 | 26 | 0 | 0 | SNMP-MIBs |
| 295 | `sinetica` | 3711 | 1 | 285 | 75 | 147 | 32 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 296 | `sonicwall` | 8741 | 5 | 276 | 189 | 0 | 41 | 15 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 297 | `smartoptics` | 30826 | 12 | 274 | 147 | 4 | 30 | 10 | 0 | SNMP-MIBs, pysnmp-mibs |
| 298 | `bintec` | 207, 272, 326, 738 | 3 | 271 | 120 | 77 | 36 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 299 | `crossbeam` | 6848 | 5 | 267 | 109 | 0 | 35 | 68 | 0 | SNMP-MIBs |
| 300 | `areca` | 14752, 18928 | 1 | 266 | 198 | 0 | 47 | 21 | 0 | SNMP-MIBs |
| 301 | `ray` | 33555 | 2 | 264 | 181 | 0 | 6 | 37 | 0 | SNMP-MIBs, pysnmp-mibs |
| 302 | `ribbon` | 1286 | 4 | 260 | 184 | 0 | 32 | 0 | 0 | SNMP-MIBs |
| 303 | `imv` | 818 | 1 | 259 | 72 | 41 | 21 | 66 | 0 | SNMP-MIBs |
| 304 | `adaptec` | 795 | 2 | 257 | 130 | 0 | 49 | 68 | 0 | SNMP-MIBs |
| 305 | `polycom` | 13885 | 2 | 249 | 131 | 0 | 33 | 43 | 0 | SNMP-MIBs |
| 306 | `primekey` | 22408 | 2 | 243 | 114 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 307 | `cumulus` | 40310 | 6 | 238 | 186 | 10 | 22 | 4 | 0 | SNMP-MIBs, netdisco-mibs |
| 308 | `sensatronics` | 16174 | 3 | 236 | 55 | 125 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 309 | `ict` | 39145 | 7 | 234 | 123 | 14 | 14 | 69 | 0 | SNMP-MIBs, pysnmp-mibs |
| 310 | `peplink` | 23695 | 7 | 233 | 141 | 0 | 46 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 311 | `planet` | 10456 | 1 | 233 | 120 | 32 | 18 | 50 | 0 | SNMP-MIBs, pysnmp-mibs |
| 312 | `profline` | 21222 | 2 | 231 | 42 | 130 | 3 | 0 | 0 | SNMP-MIBs |
| 313 | `zenitel` | 26122 | 2 | 230 | 89 | 0 | 52 | 43 | 0 | SNMP-MIBs |
| 314 | `logmaster` | 935, 9350 | 1 | 230 | 91 | 36 | 4 | 59 | 0 | SNMP-MIBs, pysnmp-mibs |
| 315 | `conteg` | 28402 | 2 | 219 | 90 | 47 | 42 | 15 | 0 | SNMP-MIBs |
| 316 | `nexans` | 266 | 1 | 218 | 61 | 54 | 14 | 24 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 317 | `orvaldi` | 21111 | 1 | 218 | 84 | 59 | 8 | 34 | 0 | SNMP-MIBs |
| 318 | `thales` | 4096 | 1 | 217 | 121 | 0 | 28 | 15 | 0 | pysnmp-mibs |
| 319 | `synology` | 6574 | 4 | 213 | 152 | 0 | 4 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 320 | `cloudgenix` | 50114 | 5 | 210 | 72 | 0 | 36 | 19 | 0 | netdisco-mibs, pysnmp-mibs |
| 321 | `mimosa` | 43356 | 4 | 209 | 135 | 0 | 24 | 4 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 322 | `megatec` | 935, 13409 | 2 | 205 | 12 | 93 | 2 | 62 | 0 | SNMP-MIBs, netdisco-mibs |
| 323 | `janitza` | 34278, 342780 | 2 | 203 | 8 | 137 | 0 | 18 | 0 | SNMP-MIBs, pysnmp-mibs |
| 324 | `keepalived` | 45, 1872, 3375, 9586, 13742 | 1 | 203 | 142 | 3 | 38 | 4 | 0 | pysnmp-mibs |
| 325 | `dataaire` | 9839 | 1 | 199 | 160 | 29 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 326 | `microsoft` | 77, 311 | 4 | 193 | 142 | 6 | 22 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 327 | `microsemi` | 601, 7428, 9070, 90700 | 3 | 193 | 42 | 7 | 7 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 328 | `ccpower` | 18642, 186420 | 1 | 193 | 75 | 61 | 0 | 44 | 0 | SNMP-MIBs, pysnmp-mibs |
| 329 | `bats` | 37069 | 1 | 187 | 130 | 2 | 0 | 0 | 0 | SNMP-MIBs |
| 330 | `aperto` | 4325 | 11 | 184 | 36 | 54 | 9 | 70 | 0 | SNMP-MIBs, pysnmp-mibs |
| 331 | `promise` | 7933, 79330 | 2 | 183 | 85 | 9 | 7 | 74 | 0 | SNMP-MIBs |
| 332 | `opennms` | 5813, 13891 | 2 | 180 | 114 | 17 | 8 | 11 | 0 | SNMP-MIBs |
| 333 | `moser-baer` | 13842 | 1 | 179 | 54 | 82 | 5 | 2 | 0 | netdisco-mibs, pysnmp-mibs |
| 334 | `ddn` | 6894 | 2 | 178 | 109 | 0 | 50 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 335 | `atto` | 4547 | 3 | 177 | 93 | 17 | 31 | 5 | 0 | pysnmp-mibs |
| 336 | `sap` | 694 | 1 | 175 | 56 | 0 | 16 | 84 | 0 | pysnmp-mibs |
| 337 | `unitrends` | 21865 | 1 | 175 | 118 | 0 | 20 | 16 | 0 | SNMP-MIBs |
| 338 | `kemp` | 12196 | 3 | 174 | 151 | 0 | 13 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 339 | `himoinsa` | 41809 | 2 | 170 | 89 | 71 | 6 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 340 | `hwgroup` | 21796 | 6 | 169 | 65 | 34 | 40 | 3 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 341 | `hytera` | 40297 | 1 | 169 | 59 | 74 | 18 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 342 | `veritas` | 207, 1302, 48328 | 6 | 167 | 28 | 0 | 0 | 75 | 0 | pysnmp-mibs |
| 343 | `ats` | 37662 | 1 | 164 | 43 | 53 | 4 | 44 | 0 | SNMP-MIBs, pysnmp-mibs |
| 344 | `versa` | 42359 | 5 | 163 | 75 | 0 | 31 | 0 | 0 | SNMP-MIBs |
| 345 | `cet` | 12551 | 2 | 163 | 108 | 0 | 21 | 4 | 0 | SNMP-MIBs |
| 346 | `uhp` | 8000 | 1 | 162 | 128 | 8 | 0 | 0 | 0 | SNMP-MIBs |
| 347 | `exinda` | 21091 | 1 | 159 | 108 | 0 | 9 | 23 | 0 | netdisco-mibs |
| 348 | `icotera` | 29865 | 2 | 158 | 98 | 12 | 12 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 349 | `packetflux` | 32050 | 7 | 156 | 69 | 36 | 27 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 350 | `hubersuhner` | 27894 | 2 | 155 | 36 | 7 | 82 | 1 | 0 | SNMP-MIBs |
| 351 | `nscrtv` | 17409 | 1 | 154 | 65 | 41 | 19 | 3 | 0 | pysnmp-mibs |
| 352 | `dismuntel` | 41809 | 1 | 151 | 68 | 68 | 5 | 1 | 0 | SNMP-MIBs |
| 353 | `ixsystems` | 50536 | 2 | 149 | 97 | 3 | 23 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 354 | `plugpower` | 17022 | 1 | 145 | 34 | 26 | 3 | 9 | 0 | pysnmp-mibs |
| 355 | `schneider` | 3833 | 1 | 138 | 93 | 0 | 32 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 356 | `cradlepoint` | 20992 | 3 | 134 | 56 | 2 | 6 | 12 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 357 | `nvent-hoffman` | 26609 | 1 | 132 | 71 | 27 | 0 | 4 | 0 | SNMP-MIBs |
| 358 | `tbs` | 51009 | 1 | 130 | 88 | 0 | 27 | 0 | 0 | SNMP-MIBs |
| 359 | `ctm` | 25868 | 2 | 128 | 90 | 0 | 0 | 17 | 0 | SNMP-MIBs, pysnmp-mibs |
| 360 | `kyocera` | 1347 | 1 | 128 | 59 | 21 | 41 | 0 | 0 | pysnmp-mibs |
| 361 | `dahua` | 4325, 1004849 | 1 | 126 | 22 | 33 | 26 | 11 | 0 | SNMP-MIBs, pysnmp-mibs |
| 362 | `ruggedcom` | 15004 | 3 | 117 | 34 | 6 | 0 | 44 | 0 | SNMP-MIBs, pysnmp-mibs |
| 363 | `squid` | 3495, 15497 | 1 | 114 | 92 | 1 | 7 | 0 | 0 | pysnmp-mibs |
| 364 | `firebrick` | 24693 | 9 | 111 | 73 | 0 | 23 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 365 | `casa` | 20858 | 7 | 111 | 37 | 22 | 22 | 0 | 0 | pysnmp-mibs |
| 366 | `albentia` | 9, 28087 | 3 | 110 | 76 | 0 | 14 | 1 | 0 | SNMP-MIBs |
| 367 | `silverpeak` | 23867 | 4 | 109 | 18 | 0 | 3 | 1 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 368 | `positron` | 20095 | 4 | 108 | 27 | 10 | 22 | 0 | 0 | SNMP-MIBs |
| 369 | `cheetah` | 1872 | 1 | 107 | 2 | 0 | 0 | 104 | 0 | SNMP-MIBs |
| 370 | `synso` | 9557 | 1 | 105 | 31 | 41 | 17 | 7 | 0 | SNMP-MIBs, pysnmp-mibs |
| 371 | `timeplex` | 16 | 1 | 105 | 63 | 8 | 8 | 22 | 0 | SNMP-MIBs |
| 372 | `alpineoe` | 52326 | 4 | 104 | 58 | 15 | 18 | 5 | 0 | SNMP-MIBs |
| 373 | `garderos` | 11, 52, 16108 | 3 | 103 | 65 | 0 | 12 | 1 | 0 | pysnmp-mibs |
| 374 | `cabletron` | 52, 97, 173 | 158 | 102 | 39 | 33 | 16 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 375 | `bosch` | 3967 | 1 | 101 | 23 | 31 | 28 | 0 | 0 | SNMP-MIBs |
| 376 | `tachyon` | 57344 | 1 | 99 | 83 | 0 | 10 | 0 | 0 | SNMP-MIBs |
| 377 | `sangoma` | 4686 | 1 | 98 | 81 | 0 | 4 | 9 | 0 | SNMP-MIBs |
| 378 | `digi` | 332 | 6 | 94 | 17 | 7 | 4 | 6 | 0 | SNMP-MIBs |
| 379 | `bison` | 2238, 11606 | 1 | 94 | 77 | 0 | 14 | 0 | 0 | SNMP-MIBs |
| 380 | `inteno` | 12919 | 1 | 94 | 29 | 52 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 381 | `swg` | 59732 | 2 | 91 | 71 | 1 | 2 | 3 | 0 | netdisco-mibs |
| 382 | `apnederland` | 29640 | 1 | 89 | 40 | 21 | 11 | 5 | 0 | pysnmp-mibs |
| 383 | `viprinet` | 35424 | 1 | 88 | 63 | 0 | 12 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 384 | `axis` | 368 | 2 | 86 | 26 | 0 | 33 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 385 | `smartbyte` | 56166 | 3 | 81 | 25 | 24 | 9 | 6 | 0 | SNMP-MIBs |
| 386 | `exagrid` | 14941 | 1 | 81 | 34 | 0 | 0 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 387 | `wis` | 62821 | 2 | 79 | 53 | 0 | 15 | 0 | 0 | SNMP-MIBs |
| 388 | `nimble` | 37447 | 1 | 79 | 71 | 0 | 4 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 389 | `comet` | 22626 | 2 | 78 | 51 | 0 | 4 | 6 | 0 | SNMP-MIBs, pysnmp-mibs |
| 390 | `cxr-networks` | 1425, 14250 | 1 | 77 | 9 | 55 | 6 | 4 | 0 | SNMP-MIBs |
| 391 | `aventail` | 4331 | 7 | 76 | 42 | 1 | 6 | 14 | 0 | SNMP-MIBs |
| 392 | `gigamon` | 26866 | 1 | 76 | 18 | 0 | 28 | 20 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 393 | `algcom` | 49136 | 2 | 75 | 56 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 394 | `asterisk` | 22736 | 1 | 75 | 63 | 0 | 6 | 0 | 62 | SNMP-MIBs |
| 395 | `exalink-fusion` | 43296 | 1 | 73 | 44 | 2 | 12 | 9 | 0 | SNMP-MIBs |
| 396 | `tycon` | 45621 | 2 | 72 | 54 | 9 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 397 | `fibernet` | 29003 | 1 | 72 | 55 | 0 | 4 | 7 | 0 | SNMP-MIBs, pysnmp-mibs |
| 398 | `dataprobe` | 1418, 1718, 3052, 4325, 30155 (+1) | 1 | 71 | 24 | 33 | 4 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 399 | `majorpower` | 40865 | 1 | 71 | 43 | 25 | 0 | 0 | 0 | SNMP-MIBs |
| 400 | `samlex` | 49075 | 1 | 69 | 47 | 3 | 6 | 1 | 0 | SNMP-MIBs |
| 401 | `altergy` | 52248 | 1 | 66 | 30 | 8 | 0 | 13 | 0 | pysnmp-mibs |
| 402 | `westmountainradio` | 15117 | 1 | 65 | 26 | 5 | 0 | 27 | 0 | SNMP-MIBs, pysnmp-mibs |
| 403 | `papouch` | 18248 | 4 | 63 | 20 | 12 | 10 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 404 | `cirpack` | 9193 | 1 | 62 | 0 | 43 | 8 | 9 | 0 | SNMP-MIBs |
| 405 | `rajant` | 34861 | 1 | 62 | 53 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 406 | `hikvision` | 39165, 50001 | 2 | 61 | 46 | 9 | 2 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 407 | `hitachi` | 116 | 1 | 60 | 29 | 0 | 15 | 4 | 0 | SNMP-MIBs, pysnmp-mibs |
| 408 | `bridgewave` | 6080 | 1 | 59 | 22 | 1 | 2 | 15 | 0 | pysnmp-mibs |
| 409 | `montclair` | 52, 1385, 3652, 17713, 41036 (+1) | 1 | 59 | 41 | 16 | 0 | 0 | 0 | SNMP-MIBs |
| 410 | `northerndesign` | 37778 | 1 | 59 | 58 | 0 | 0 | 0 | 0 | netdisco-mibs |
| 411 | `ionodes` | 40748 | 1 | 58 | 29 | 0 | 8 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 412 | `librenms` | 60652 | 2 | 56 | 43 | 0 | 6 | 1 | 0 | SNMP-MIBs |
| 413 | `vigintos` | 27993 | 2 | 55 | 31 | 3 | 16 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 414 | `sarian` | 16378 | 1 | 54 | 41 | 0 | 2 | 0 | 0 | SNMP-MIBs |
| 415 | `veeam` | 31023 | 1 | 53 | 33 | 0 | 0 | 16 | 0 | SNMP-MIBs, pysnmp-mibs |
| 416 | `netelastic` | 54268 | 5 | 52 | 33 | 0 | 10 | 0 | 0 | SNMP-MIBs |
| 417 | `innovaphone` | 6666 | 1 | 51 | 32 | 1 | 10 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 418 | `glassway` | 17409 | 7 | 49 | 25 | 7 | 13 | 1 | 0 | SNMP-MIBs |
| 419 | `trendnet` | 28866 | 1 | 49 | 24 | 16 | 4 | 0 | 0 | netdisco-mibs |
| 420 | `ifotec` | 21362 | 2 | 47 | 22 | 0 | 11 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 421 | `apple` | 63 | 1 | 47 | 31 | 3 | 6 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 422 | `avamar` | 15597 | 1 | 47 | 32 | 0 | 0 | 2 | 0 | pysnmp-mibs |
| 423 | `novell` | 23 | 7 | 45 | 8 | 2 | 18 | 6 | 0 | SNMP-MIBs, pysnmp-mibs |
| 424 | `ascom` | 27614 | 1 | 45 | 20 | 0 | 4 | 14 | 0 | SNMP-MIBs, pysnmp-mibs |
| 425 | `tsl` | 6853 | 1 | 45 | 16 | 18 | 4 | 4 | 0 | pysnmp-mibs |
| 426 | `confmon` | 14296 | 1 | 44 | 32 | 0 | 0 | 1 | 0 | SNMP-MIBs |
| 427 | `esphome` | — | 2 | 42 | 26 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 428 | `ignitenet` | 52, 259, 47307 | 2 | 41 | 29 | 0 | 6 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 429 | `pica8` | 35098 | 1 | 41 | 24 | 2 | 4 | 0 | 0 | SNMP-MIBs, netdisco-mibs, pysnmp-mibs |
| 430 | `extrahop` | 32015 | 1 | 40 | 29 | 0 | 0 | 2 | 0 | SNMP-MIBs, pysnmp-mibs |
| 431 | `ucopia` | 31218 | 1 | 40 | 26 | 1 | 0 | 1 | 0 | SNMP-MIBs, pysnmp-mibs |
| 432 | `mystro` | 14373 | 2 | 39 | 17 | 0 | 6 | 3 | 0 | pysnmp-mibs |
| 433 | `bdt` | 20884 | 1 | 38 | 18 | 0 | 0 | 12 | 0 | SNMP-MIBs |
| 434 | `era` | 11588 | 1 | 38 | 20 | 0 | 0 | 12 | 0 | SNMP-MIBs |
| 435 | `wollongong` | 6 | 1 | 36 | 18 | 3 | 0 | 0 | 0 | pysnmp-mibs |
| 436 | `packetpower` | 33688 | 1 | 33 | 14 | 0 | 13 | 0 | 0 | SNMP-MIBs |
| 437 | `innovative` | 39145 | 1 | 31 | 18 | 1 | 6 | 4 | 0 | SNMP-MIBs |
| 438 | `zmtel` | 21239, 23695, 34592, 38595 | 1 | 31 | 29 | 2 | 0 | 0 | 0 | SNMP-MIBs |
| 439 | `exeltech` | 30320 | 1 | 29 | 22 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 440 | `netonix` | 46242 | 1 | 28 | 10 | 0 | 12 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 441 | `barco` | 7312 | 1 | 27 | 11 | 0 | 0 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 442 | `bke` | 27533 | 1 | 25 | 14 | 1 | 2 | 1 | 0 | SNMP-MIBs |
| 443 | `teradici` | 25071 | 1 | 25 | 16 | 0 | 4 | 0 | 0 | pysnmp-mibs |
| 444 | `timemachines` | 54414 | 1 | 24 | 16 | 0 | 0 | 4 | 0 | SNMP-MIBs |
| 445 | `pure` | 40482 | 1 | 22 | 6 | 0 | 7 | 3 | 0 | pysnmp-mibs |
| 446 | `solidoptics` | 51628 | 1 | 22 | 9 | 0 | 6 | 0 | 0 | SNMP-MIBs |
| 447 | `jacques` | 49759 | 1 | 21 | 1 | 0 | 6 | 4 | 0 | pysnmp-mibs |
| 448 | `supervyse` | 45065 | 1 | 17 | 8 | 2 | 3 | 0 | 0 | SNMP-MIBs |
| 449 | `greenbone` | 35847 | 1 | 16 | 8 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 450 | `halon` | 33234 | 1 | 16 | 10 | 0 | 2 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 451 | `controlbox` | 17095 | 1 | 15 | 8 | 0 | 0 | 3 | 0 | SNMP-MIBs, pysnmp-mibs |
| 452 | `2n` | 6530 | 1 | 14 | 10 | 0 | 2 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 453 | `telco-systems` | 738 | 75 | 13 | 0 | 3 | 4 | 0 | 0 | SNMP-MIBs |
| 454 | `quagga` | 3319 | 2 | 13 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 455 | `gandi` | 26384 | 1 | 11 | 5 | 0 | 5 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 456 | `panasonic` | 258 | 1 | 11 | 0 | 0 | 7 | 1 | 0 | SNMP-MIBs |
| 457 | `one4net` | 12196 | 4 | 10 | 7 | 0 | 2 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 458 | `baicells` | 53058 | 1 | 10 | 1 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 459 | `eso` | 14832 | 2 | 9 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 460 | `halcyon` | 1242 | 1 | 9 | 3 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 461 | `andrew` | 331 | 1 | 7 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 462 | `supercap` | — | 1 | 7 | 1 | 0 | 2 | 0 | 0 | SNMP-MIBs |
| 463 | `freebsd` | 2238 | 1 | 6 | 0 | 0 | 0 | 0 | 0 | pysnmp-mibs |
| 464 | `observium` | 36602 | 1 | 5 | 2 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 465 | `optc` | 17534 | 1 | 5 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 466 | `williams` | 9600 | 1 | 2 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 467 | `whisp` | 161 | 5 | 1 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 468 | `digium` | 22736 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, pysnmp-mibs |
| 469 | `nagios` | 20006 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 470 | `torokina` | 29599 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 471 | `sle` | — | 47 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 472 | `colubris` | 8744 | 35 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 473 | `meru` | 15983 | 26 | 0 | 0 | 0 | 0 | 0 | 0 | netdisco-mibs |
| 474 | `trapeze` | 14525 | 25 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 475 | `e5` | 6321 | 18 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 476 | `rapidstream` | 2272, 4355 | 11 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 477 | `lanoptics` | 224 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 478 | `packetfront` | 9303 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 479 | `scientific` | 1429 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 480 | `giganet` | 2281 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 481 | `kcp` | 3854 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 482 | `phoenixtec` | 935 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 483 | `skyhigh` | 59732 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 484 | `swichtec` | 1918 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 485 | `symbol` | — | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 486 | `xedia` | 838 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 487 | `argus` | 7309 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 488 | `beijing` | 8886 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 489 | `c-c` | 18642 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 490 | `cabletelevision` | 4491 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 491 | `cache` | 3417 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 492 | `calista` | 7505 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 493 | `china` | 5875 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 494 | `compatible` | 255 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 495 | `edfa` | 17409 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 496 | `elitecore` | 21067 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 497 | `extra` | 32015 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 498 | `hcl` | 1694 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 499 | `info` | 7779 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 500 | `intel` | 3183 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 501 | `iron` | 15497 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 502 | `lan` | 77 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 503 | `lannair` | 710 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 504 | `latitude` | 7185 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 505 | `lucent` | 1751 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | pysnmp-mibs |
| 506 | `meraki` | 29671 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 507 | `merlin` | 705 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 508 | `open` | 30155 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 509 | `optical` | 1869 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 510 | `peribit` | 8239 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 511 | `purestorage` | 40482 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 512 | `racom` | 33555 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 513 | `rad` | 164 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs, netdisco-mibs |
| 514 | `sandvine` | 15397 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 515 | `sigma` | 97 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 516 | `smart` | 30826 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 517 | `super` | 10876 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 518 | `telesend` | 1570 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 519 | `wheel` | 2252 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
| 520 | `witchos` | 48690 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | SNMP-MIBs |
