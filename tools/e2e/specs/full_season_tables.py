"""What `tests/e2e/08-full-season.md` pastes and the tables it gives, by the number of the step that gives each. They
are typed from the spec, and never worked out by the bot. The two are changed together."""
from __future__ import annotations

from dataclasses import dataclass

#: What each step pastes, a step that repeats an earlier one's paste left out. The answers to a check-in, and the results
#: of a session.
PASTES = {
    6: """\
<@9000000000000000001>, tentative
<@9000000000000000002>, accept
<@9000000000000000003>, accept
<@9000000000000000004>, accept
<@9000000000000000005>, decline
<@9000000000000000006>, accept
<@9000000000000000007>, accept
<@9000000000000000008>, accept
<@9000000000000000009>, tentative
<@9000000000000000010>, accept
<@9000000000000000011>, accept
<@9000000000000000012>, accept
<@9000000000000000013>, accept
<@9000000000000000014>, accept
<@9000000000000000015>, accept
<@9000000000000000016>, accept
<@9000000000000000017>, accept
<@9000000000000000018>, accept
<@9000000000000000019>, accept
<@9000000000000000020>, accept
<@9000000000000000021>, accept
<@9000000000000000023>, accept
<@9000000000000000024>, decline""",
    8: """\
<@9000000000000000011>, accept
<@9000000000000000025>, accept
<@9000000000000000026>, accept
<@9000000000000000027>, accept
<@9000000000000000028>, accept
<@9000000000000000029>, accept
<@9000000000000000030>, tentative
<@9000000000000000031>, accept
<@9000000000000000032>, accept
<@9000000000000000033>, accept
<@9000000000000000034>, accept
<@9000000000000000035>, accept
<@9000000000000000036>, accept
<@9000000000000000037>, accept
<@9000000000000000038>, accept
<@9000000000000000039>, accept
<@9000000000000000040>, accept
<@9000000000000000041>, accept
<@9000000000000000042>, accept
<@9000000000000000043>, accept
<@9000000000000000044>, accept
<@9000000000000000045>, accept""",
    11: """\
<@9000000000000000022>, accept
<@9000000000000000001>, decline
<@9000000000000000005>, accept
<@9000000000000000009>, accept
<@9000000000000000024>, accept""",
    17: """\
1, <@9000000000000000008>, DLT, Soft, 1:27.100, N/A
2, <@9000000000000000011>, FOX, Soft, 1:27.250, +0.150
3, <@9000000000000000018>, IND, Soft, 1:27.400, +0.300
4, <@9000000000000000005>, CHL, Soft, 1:27.550, +0.450
5, <@9000000000000000002>, ALP, Soft, 1:27.700, +0.600
6, <@9000000000000000019>, JLT, Soft, 1:27.850, +0.750
7, <@9000000000000000015>, HTL, Soft, 1:28.000, +0.900
8, <@9000000000000000009>, ECH, Soft, 1:28.150, +1.050
9, <@9000000000000000013>, GLF, Soft, 1:28.300, +1.200
10, <@9000000000000000003>, BRV, Soft, 1:28.450, +1.350
11, <@9000000000000000021>, KLO, Medium, 1:28.600, +1.500
12, <@9000000000000000023>, ALP, Medium, 1:28.750, +1.650
13, <@9000000000000000012>, FOX, Medium, 1:28.900, +1.800
14, <@9000000000000000007>, DLT, Medium, 1:29.050, +1.950
15, <@9000000000000000017>, IND, Medium, 1:29.200, +2.100
16, <@9000000000000000006>, CHL, Medium, 1:29.350, +2.250
17, <@9000000000000000020>, JLT, Hard, 1:29.500, +2.400
18, <@9000000000000000016>, HTL, Hard, 1:29.650, +2.550
19, <@9000000000000000010>, ECH, Hard, 1:29.800, +2.700
20, <@9000000000000000014>, GLF, Hard, 1:29.950, +2.850
21, <@9000000000000000004>, BRV, Hard, 1:30.100, +3.000
22, <@9000000000000000022>, KLO, Hard, 1:30.250, +3.150""",
    18: """\
1, <@9000000000000000011>, FOX, 1:25:12.345, 1:29.100, N/A
2, <@9000000000000000008>, DLT, +2.100, 1:29.450, N/A
3, <@9000000000000000018>, IND, +4.000, 1:29.500, N/A
4, <@9000000000000000005>, CHL, +6.500, 1:29.600, N/A
5, <@9000000000000000002>, ALP, +11.000, 1:29.700, N/A
6, <@9000000000000000019>, JLT, +14.250, 1:29.800, N/A
7, <@9000000000000000015>, HTL, +17.300, 1:29.850, N/A
8, <@9000000000000000009>, ECH, +20.400, 1:29.900, N/A
9, <@9000000000000000013>, GLF, +23.500, 1:29.950, N/A
10, <@9000000000000000003>, BRV, +26.600, 1:30.000, N/A
11, <@9000000000000000021>, KLO, +29.700, 1:30.050, N/A
12, <@9000000000000000023>, ALP, +32.800, 1:30.100, N/A
13, <@9000000000000000012>, FOX, +35.900, 1:30.150, N/A
14, <@9000000000000000007>, DLT, +39.000, 1:30.200, N/A
15, <@9000000000000000017>, IND, +42.100, 1:30.250, N/A
16, <@9000000000000000006>, CHL, +45.200, 1:30.300, N/A
17, <@9000000000000000020>, JLT, +48.300, 1:30.350, N/A
18, <@9000000000000000016>, HTL, +51.400, 1:30.400, N/A
19, <@9000000000000000010>, ECH, +54.500, 1:30.450, N/A
20, <@9000000000000000014>, GLF, +1 Lap, 1:30.500, N/A
21, <@9000000000000000004>, BRV, DNF, N/A, N/A
22, <@9000000000000000022>, KLO, DNF, N/A, N/A""",
    25: """\
1, <@9000000000000000032>, FOX, Soft, 1:20.100, N/A
2, <@9000000000000000025>, ALP, Soft, 1:20.200, +0.100
3, <@9000000000000000038>, IND, Soft, 1:20.300, +0.200
4, <@9000000000000000027>, CHL, Soft, 1:20.400, +0.300
5, <@9000000000000000028>, DLT, Soft, 1:20.500, +0.400
6, <@9000000000000000030>, ECH, Soft, 1:20.600, +0.500
7, <@9000000000000000034>, GLF, Soft, 1:20.700, +0.600
8, <@9000000000000000036>, HTL, Soft, 1:20.800, +0.700
9, <@9000000000000000040>, JLT, Soft, 1:20.900, +0.800
10, <@9000000000000000042>, KLO, Soft, 1:21.000, +0.900
11, <@9000000000000000026>, ALP, Medium, 1:21.100, +1.000
12, <@9000000000000000029>, DLT, Medium, 1:21.200, +1.100
13, <@9000000000000000031>, ECH, Medium, 1:21.300, +1.200
14, <@9000000000000000033>, FOX, Medium, 1:21.400, +1.300
15, <@9000000000000000035>, GLF, Medium, 1:21.500, +1.400
16, <@9000000000000000037>, HTL, Hard, 1:21.600, +1.500
17, <@9000000000000000039>, IND, Hard, 1:21.700, +1.600
18, <@9000000000000000041>, JLT, Hard, 1:21.800, +1.700
19, <@9000000000000000043>, KLO, Hard, 1:21.900, +1.800
20, <@9000000000000000011>, BRV, Hard, 1:21.950, +1.850
21, <@9000000000000000044>, BRV, Hard, 1:22.000, +1.900
22, <@9000000000000000045>, CHL, Hard, 1:22.100, +2.000""",
    26: """\
1, <@9000000000000000025>, ALP, 1:15:30.000, 1:21.900, N/A
2, <@9000000000000000032>, FOX, +1.500, 1:21.800, N/A
3, <@9000000000000000027>, CHL, +3.000, 1:21.000, N/A
4, <@9000000000000000028>, DLT, +4.500, 1:21.850, N/A
5, <@9000000000000000038>, IND, +6.000, 1:21.950, N/A
6, <@9000000000000000030>, ECH, +7.600, 1:22.000, 5.000
7, <@9000000000000000034>, GLF, +9.000, 1:22.050, N/A
8, <@9000000000000000036>, HTL, +10.500, 1:22.100, N/A
9, <@9000000000000000040>, JLT, +12.000, 1:22.150, N/A
10, <@9000000000000000042>, KLO, +13.500, 1:22.200, N/A
11, <@9000000000000000026>, ALP, +15.000, 1:22.250, N/A
12, <@9000000000000000029>, DLT, +16.500, 1:22.300, N/A
13, <@9000000000000000031>, ECH, +18.000, 1:22.350, N/A
14, <@9000000000000000033>, FOX, +19.500, 1:22.400, N/A
15, <@9000000000000000035>, GLF, +21.000, 1:22.450, N/A
16, <@9000000000000000011>, BRV, +22.500, 1:22.500, N/A
17, <@9000000000000000037>, HTL, +24.000, 1:22.500, N/A
18, <@9000000000000000039>, IND, +25.500, 1:22.550, N/A
19, <@9000000000000000041>, JLT, +1 Lap, 1:22.600, N/A
20, <@9000000000000000043>, KLO, DNF, N/A, N/A
21, <@9000000000000000044>, BRV, DNS, N/A, N/A
22, <@9000000000000000045>, CHL, DSQ, N/A, N/A""",
    33: """\
<@9000000000000000001>, accept
<@9000000000000000002>, accept
<@9000000000000000003>, accept
<@9000000000000000004>, accept
<@9000000000000000005>, accept
<@9000000000000000006>, accept
<@9000000000000000007>, accept
<@9000000000000000008>, accept
<@9000000000000000009>, tentative
<@9000000000000000010>, accept
<@9000000000000000011>, accept
<@9000000000000000012>, accept
<@9000000000000000013>, accept
<@9000000000000000014>, accept
<@9000000000000000015>, accept
<@9000000000000000017>, accept
<@9000000000000000018>, accept
<@9000000000000000019>, accept
<@9000000000000000020>, accept
<@9000000000000000021>, accept
<@9000000000000000023>, accept""",
    34: """\
<@9000000000000000011>, accept
<@9000000000000000025>, accept
<@9000000000000000026>, accept
<@9000000000000000027>, accept
<@9000000000000000028>, accept
<@9000000000000000029>, accept
<@9000000000000000030>, accept
<@9000000000000000031>, accept
<@9000000000000000032>, accept
<@9000000000000000033>, accept
<@9000000000000000034>, accept
<@9000000000000000035>, accept
<@9000000000000000036>, accept
<@9000000000000000038>, accept
<@9000000000000000039>, decline
<@9000000000000000040>, accept
<@9000000000000000041>, accept
<@9000000000000000042>, accept
<@9000000000000000043>, accept
<@9000000000000000044>, accept""",
    38: """\
1, <@9000000000000000008>, DLT, Soft, 1:27.100, N/A
2, <@9000000000000000011>, FOX, Soft, 1:27.250, +0.150
3, <@9000000000000000018>, IND, Soft, 1:27.400, +0.300
4, <@9000000000000000005>, CHL, Soft, 1:27.550, +0.450
5, <@9000000000000000002>, ALP, Soft, 1:27.700, +0.600
6, <@9000000000000000019>, JLT, Soft, 1:27.850, +0.750
7, <@9000000000000000015>, HTL, Soft, 1:28.000, +0.900
8, <@9000000000000000013>, GLF, Soft, 1:28.300, +1.200
9, <@9000000000000000003>, BRV, Soft, 1:28.450, +1.350
10, <@9000000000000000021>, KLO, Medium, 1:28.600, +1.500
11, <@9000000000000000001>, ALP, Medium, 1:28.750, +1.650
12, <@9000000000000000012>, FOX, Medium, 1:28.900, +1.800
13, <@9000000000000000007>, DLT, Medium, 1:29.050, +1.950
14, <@9000000000000000017>, IND, Medium, 1:29.200, +2.100
15, <@9000000000000000006>, CHL, Medium, 1:29.350, +2.250
16, <@9000000000000000020>, JLT, Hard, 1:29.500, +2.400
17, <@9000000000000000024>, HTL, Hard, 1:29.650, +2.550
18, <@9000000000000000010>, ECH, Hard, 1:29.800, +2.700
19, <@9000000000000000014>, GLF, Hard, 1:29.950, +2.850
20, <@9000000000000000022>, KLO, Hard, 1:30.250, +3.150""",
    39: """\
1, <@9000000000000000011>, FOX, 1:25:12.345, 1:29.100, N/A
2, <@9000000000000000008>, DLT, +2.100, 1:29.450, N/A
3, <@9000000000000000018>, IND, +4.000, 1:29.500, N/A
4, <@9000000000000000005>, CHL, +6.500, 1:29.600, N/A
5, <@9000000000000000002>, ALP, +11.000, 1:29.700, N/A
6, <@9000000000000000019>, JLT, +14.250, 1:29.800, N/A
7, <@9000000000000000015>, HTL, +17.300, 1:29.850, N/A
8, <@9000000000000000013>, GLF, +23.500, 1:29.950, N/A
9, <@9000000000000000003>, BRV, +26.600, 1:30.000, N/A
10, <@9000000000000000021>, KLO, +29.700, 1:30.050, N/A
11, <@9000000000000000001>, ALP, +32.800, 1:30.100, N/A
12, <@9000000000000000012>, FOX, +35.900, 1:30.150, N/A
13, <@9000000000000000007>, DLT, +39.000, 1:30.200, N/A
14, <@9000000000000000017>, IND, +42.100, 1:30.250, N/A
15, <@9000000000000000006>, CHL, +45.200, 1:30.300, N/A
16, <@9000000000000000020>, JLT, +48.300, 1:30.350, N/A
17, <@9000000000000000024>, HTL, +51.400, 1:30.400, N/A
18, <@9000000000000000010>, ECH, +54.500, 1:30.450, N/A
19, <@9000000000000000014>, GLF, +1 Lap, 1:30.500, N/A
20, <@9000000000000000022>, KLO, DNF, N/A, N/A""",
    51: """\
1, <@9000000000000000032>, FOX, Soft, 1:20.100, N/A
2, <@9000000000000000025>, ALP, Soft, 1:20.200, +0.100
3, <@9000000000000000038>, IND, Soft, 1:20.300, +0.200
4, <@9000000000000000027>, CHL, Soft, 1:20.400, +0.300
5, <@9000000000000000028>, DLT, Soft, 1:20.500, +0.400
6, <@9000000000000000030>, ECH, Soft, 1:20.600, +0.500
7, <@9000000000000000034>, GLF, Soft, 1:20.700, +0.600
8, <@9000000000000000036>, HTL, Soft, 1:20.800, +0.700
9, <@9000000000000000040>, JLT, Soft, 1:20.900, +0.800
10, <@9000000000000000042>, KLO, Soft, 1:21.000, +0.900
11, <@9000000000000000026>, ALP, Medium, 1:21.100, +1.000
12, <@9000000000000000029>, DLT, Medium, 1:21.200, +1.100
13, <@9000000000000000031>, ECH, Medium, 1:21.300, +1.200
14, <@9000000000000000033>, FOX, Medium, 1:21.400, +1.300
15, <@9000000000000000035>, GLF, Medium, 1:21.500, +1.400
16, <@9000000000000000041>, JLT, Hard, 1:21.800, +1.700
17, <@9000000000000000043>, KLO, Hard, 1:21.900, +1.800
18, <@9000000000000000011>, BRV, Hard, 1:22.000, +1.900
19, <@9000000000000000044>, IND, Hard, 1:22.100, +2.000
20, <@9000000000000000045>, HTL, Hard, 1:22.200, +2.100""",
    52: """\
1, <@9000000000000000025>, ALP, 1:15:30.000, 1:21.900, N/A
2, <@9000000000000000032>, FOX, +1.500, 1:21.800, N/A
3, <@9000000000000000027>, CHL, +3.000, 1:21.000, N/A
4, <@9000000000000000028>, DLT, +4.500, 1:21.850, N/A
5, <@9000000000000000038>, IND, +6.000, 1:21.950, N/A
6, <@9000000000000000030>, ECH, +7.500, 1:22.000, N/A
7, <@9000000000000000034>, GLF, +9.000, 1:22.050, N/A
8, <@9000000000000000036>, HTL, +10.500, 1:22.100, N/A
9, <@9000000000000000040>, JLT, +12.000, 1:22.150, N/A
10, <@9000000000000000042>, KLO, +13.500, 1:22.200, N/A
11, <@9000000000000000026>, ALP, +15.000, 1:22.250, N/A
12, <@9000000000000000029>, DLT, +16.500, 1:22.300, N/A
13, <@9000000000000000031>, ECH, +18.000, 1:22.350, N/A
14, <@9000000000000000033>, FOX, +19.500, 1:22.400, N/A
15, <@9000000000000000035>, GLF, +21.000, 1:22.450, N/A
16, <@9000000000000000041>, JLT, +22.500, 1:22.500, N/A
17, <@9000000000000000011>, BRV, +24.000, 1:22.550, N/A
18, <@9000000000000000044>, IND, +25.500, 1:22.600, N/A
19, <@9000000000000000045>, HTL, +1 Lap, 1:22.650, N/A
20, <@9000000000000000043>, KLO, DNF, N/A, N/A""",
    53: """\
1, <@9000000000000000032>, FOX, 1:15:30.000, 1:21.900, N/A
2, <@9000000000000000025>, ALP, +1.500, 1:21.800, N/A
3, <@9000000000000000027>, CHL, +3.000, 1:21.000, N/A
4, <@9000000000000000028>, DLT, +4.500, 1:21.850, N/A
5, <@9000000000000000038>, IND, +6.000, 1:21.950, N/A
6, <@9000000000000000030>, ECH, +7.500, 1:22.000, N/A
7, <@9000000000000000034>, GLF, +9.000, 1:22.050, N/A
8, <@9000000000000000036>, HTL, +10.500, 1:22.100, N/A
9, <@9000000000000000040>, JLT, +12.000, 1:22.150, N/A
10, <@9000000000000000042>, KLO, +13.500, 1:22.200, N/A
11, <@9000000000000000026>, ALP, +15.000, 1:22.250, N/A
12, <@9000000000000000029>, DLT, +16.500, 1:22.300, N/A
13, <@9000000000000000031>, ECH, +18.000, 1:22.350, N/A
14, <@9000000000000000033>, FOX, +19.500, 1:22.400, N/A
15, <@9000000000000000035>, GLF, +21.000, 1:22.450, N/A
16, <@9000000000000000041>, JLT, +22.500, 1:22.500, N/A
17, <@9000000000000000011>, BRV, +24.000, 1:22.550, N/A
18, <@9000000000000000044>, IND, +25.500, 1:22.600, N/A
19, <@9000000000000000045>, HTL, +1 Lap, 1:22.650, N/A
20, <@9000000000000000043>, KLO, DNF, N/A, N/A""",
    63: """\
<@9000000000000000001>, accept
<@9000000000000000002>, accept
<@9000000000000000003>, accept
<@9000000000000000004>, accept
<@9000000000000000005>, accept
<@9000000000000000006>, accept
<@9000000000000000007>, accept
<@9000000000000000008>, accept
<@9000000000000000009>, accept
<@9000000000000000010>, accept
<@9000000000000000011>, accept
<@9000000000000000012>, accept
<@9000000000000000013>, accept
<@9000000000000000014>, accept
<@9000000000000000015>, accept
<@9000000000000000017>, accept
<@9000000000000000018>, accept
<@9000000000000000019>, accept
<@9000000000000000020>, accept
<@9000000000000000021>, accept
<@9000000000000000022>, accept
<@9000000000000000023>, decline
<@9000000000000000024>, decline""",
    65: """\
<@9000000000000000011>, decline
<@9000000000000000025>, accept
<@9000000000000000026>, accept
<@9000000000000000027>, accept
<@9000000000000000028>, accept
<@9000000000000000029>, accept
<@9000000000000000030>, accept
<@9000000000000000031>, accept
<@9000000000000000032>, accept
<@9000000000000000033>, accept
<@9000000000000000034>, accept
<@9000000000000000035>, accept
<@9000000000000000036>, accept
<@9000000000000000038>, accept
<@9000000000000000039>, accept
<@9000000000000000040>, accept
<@9000000000000000041>, accept
<@9000000000000000042>, accept
<@9000000000000000043>, accept
<@9000000000000000044>, accept""",
    68: """\
1, <@9000000000000000008>, DLT, Soft, 1:27.100, N/A
2, <@9000000000000000011>, FOX, Soft, 1:27.250, +0.150
3, <@9000000000000000018>, IND, Soft, 1:27.400, +0.300
4, <@9000000000000000005>, CHL, Soft, 1:27.550, +0.450
5, <@9000000000000000002>, ALP, Soft, 1:27.700, +0.600
6, <@9000000000000000019>, JLT, Soft, 1:27.850, +0.750
7, <@9000000000000000015>, HTL, Soft, 1:28.000, +0.900
8, <@9000000000000000009>, ECH, Soft, 1:28.150, +1.050
9, <@9000000000000000013>, GLF, Soft, 1:28.300, +1.200
10, <@9000000000000000003>, BRV, Soft, 1:28.450, +1.350
11, <@9000000000000000021>, KLO, Medium, 1:28.600, +1.500
12, <@9000000000000000001>, ALP, Medium, 1:28.750, +1.650
13, <@9000000000000000012>, FOX, Medium, 1:28.900, +1.800
14, <@9000000000000000007>, DLT, Medium, 1:29.050, +1.950
15, <@9000000000000000017>, IND, Medium, 1:29.200, +2.100
16, <@9000000000000000006>, CHL, Medium, 1:29.350, +2.250
17, <@9000000000000000020>, JLT, Hard, 1:29.500, +2.400
18, <@9000000000000000016>, HTL, Hard, 1:29.650, +2.550
19, <@9000000000000000010>, ECH, Hard, 1:29.800, +2.700
20, <@9000000000000000014>, GLF, Hard, 1:29.950, +2.850
21, <@9000000000000000004>, BRV, Hard, 1:30.100, +3.000
22, <@9000000000000000022>, KLO, Hard, 1:30.250, +3.150""",
    69: """\
1, <@9000000000000000011>, FOX, 1:25:12.345, 1:29.100, N/A
2, <@9000000000000000008>, DLT, +2.100, 1:29.450, N/A
3, <@9000000000000000018>, IND, +4.000, 1:29.500, N/A
4, <@9000000000000000005>, CHL, +6.500, 1:29.600, N/A
5, <@9000000000000000002>, ALP, +11.000, 1:29.700, N/A
6, <@9000000000000000019>, JLT, +14.250, 1:29.800, N/A
7, <@9000000000000000015>, HTL, +17.300, 1:29.850, N/A
8, <@9000000000000000009>, ECH, +20.400, 1:29.900, N/A
9, <@9000000000000000013>, GLF, +23.500, 1:29.950, N/A
10, <@9000000000000000003>, BRV, +26.600, 1:30.000, N/A
11, <@9000000000000000021>, KLO, +29.700, 1:30.050, N/A
12, <@9000000000000000001>, ALP, +32.800, 1:30.100, N/A
13, <@9000000000000000012>, FOX, +35.900, 1:30.150, N/A
14, <@9000000000000000007>, DLT, +39.000, 1:30.200, N/A
15, <@9000000000000000006>, CHL, +42.100, 1:30.250, N/A
16, <@9000000000000000017>, IND, +45.200, 1:30.300, N/A
17, <@9000000000000000020>, JLT, +48.300, 1:30.350, N/A
18, <@9000000000000000016>, HTL, +51.400, 1:30.400, N/A
19, <@9000000000000000010>, ECH, +54.500, 1:30.450, N/A
20, <@9000000000000000014>, GLF, +1 Lap, 1:30.500, N/A
21, <@9000000000000000004>, BRV, DNF, N/A, N/A
22, <@9000000000000000022>, KLO, DNF, N/A, N/A""",
    75: """\
1, <@9000000000000000032>, FOX, Soft, 1:20.100, N/A
2, <@9000000000000000025>, ALP, Soft, 1:20.200, +0.100
3, <@9000000000000000038>, IND, Soft, 1:20.300, +0.200
4, <@9000000000000000027>, CHL, Soft, 1:20.400, +0.300
5, <@9000000000000000028>, DLT, Soft, 1:20.500, +0.400
6, <@9000000000000000030>, ECH, Soft, 1:20.600, +0.500
7, <@9000000000000000034>, GLF, Soft, 1:20.700, +0.600
8, <@9000000000000000036>, HTL, Soft, 1:20.800, +0.700
9, <@9000000000000000040>, JLT, Soft, 1:20.900, +0.800
10, <@9000000000000000042>, KLO, Soft, 1:21.000, +0.900
11, <@9000000000000000026>, ALP, Medium, 1:21.100, +1.000
12, <@9000000000000000029>, DLT, Medium, 1:21.200, +1.100
13, <@9000000000000000031>, ECH, Medium, 1:21.300, +1.200
14, <@9000000000000000033>, FOX, Medium, 1:21.400, +1.300
15, <@9000000000000000035>, GLF, Medium, 1:21.500, +1.400
16, <@9000000000000000039>, IND, Hard, 1:21.700, +1.600
17, <@9000000000000000041>, JLT, Hard, 1:21.800, +1.700
18, <@9000000000000000043>, KLO, Hard, 1:21.900, +1.800
19, <@9000000000000000045>, HTL, Hard, 1:22.000, +1.900
20, <@9000000000000000044>, BRV, Hard, 1:22.100, +2.000""",
    77: """\
1, <@9000000000000000025>, ALP, 1:15:30.000, 1:21.900, N/A
2, <@9000000000000000032>, FOX, +1.500, 1:21.800, N/A
3, <@9000000000000000027>, CHL, +3.000, 1:21.000, N/A
4, <@9000000000000000038>, IND, +4.500, 1:21.850, N/A
5, <@9000000000000000028>, DLT, +6.000, 1:21.950, N/A
6, <@9000000000000000030>, ECH, +7.500, 1:22.000, N/A
7, <@9000000000000000034>, GLF, +9.000, 1:22.050, N/A
8, <@9000000000000000036>, HTL, +10.500, 1:22.100, N/A
9, <@9000000000000000040>, JLT, +12.000, 1:22.150, N/A
10, <@9000000000000000042>, KLO, +13.500, 1:22.200, N/A
11, <@9000000000000000026>, ALP, +15.000, 1:22.250, N/A
12, <@9000000000000000029>, DLT, +16.500, 1:22.300, N/A
13, <@9000000000000000031>, ECH, +18.000, 1:22.350, N/A
14, <@9000000000000000033>, FOX, +19.500, 1:22.400, N/A
15, <@9000000000000000035>, GLF, +21.000, 1:22.450, N/A
16, <@9000000000000000039>, IND, +22.500, 1:22.500, N/A
17, <@9000000000000000041>, JLT, +24.000, 1:20.900, N/A
18, <@9000000000000000045>, HTL, +25.500, 1:22.600, N/A
19, <@9000000000000000043>, KLO, DNF, N/A, N/A
20, <@9000000000000000044>, BRV, +1 Lap, 1:22.650, N/A""",
    78: """\
1, <@9000000000000000025>, ALP, 1:15:30.000, 1:21.900, N/A
2, <@9000000000000000032>, FOX, +1.500, 1:21.800, N/A
3, <@9000000000000000027>, CHL, +3.000, 1:21.000, N/A
4, <@9000000000000000038>, IND, +4.500, 1:21.850, N/A
5, <@9000000000000000028>, DLT, +6.000, 1:21.950, N/A
6, <@9000000000000000030>, ECH, +7.500, 1:22.000, N/A
7, <@9000000000000000034>, GLF, +9.000, 1:22.050, N/A
8, <@9000000000000000036>, HTL, +10.500, 1:22.100, N/A
9, <@9000000000000000040>, JLT, +12.000, 1:22.150, N/A
10, <@9000000000000000042>, KLO, +13.500, 1:22.200, N/A
11, <@9000000000000000026>, ALP, +15.000, 1:22.250, N/A
12, <@9000000000000000029>, DLT, +16.500, 1:22.300, N/A
13, <@9000000000000000031>, ECH, +18.000, 1:22.350, N/A
14, <@9000000000000000033>, FOX, +19.500, 1:22.400, N/A
15, <@9000000000000000035>, GLF, +21.000, 1:22.450, N/A
16, <@9000000000000000039>, IND, +22.500, 1:22.500, N/A
17, <@9000000000000000041>, JLT, +24.000, 1:20.900, N/A
18, <@9000000000000000045>, HTL, +25.500, 1:22.600, N/A
19, <@9000000000000000044>, BRV, +1 Lap, 1:22.650, N/A
20, <@9000000000000000043>, KLO, DNF, N/A, N/A""",
    84: """\
1, <@9000000000000000008>, DLT, 1:25:12.345, 1:29.100, N/A
2, <@9000000000000000011>, FOX, +2.100, 1:29.450, N/A
3, <@9000000000000000018>, IND, +4.000, 1:29.500, N/A
4, <@9000000000000000005>, CHL, +6.500, 1:29.600, N/A
5, <@9000000000000000002>, ALP, +11.000, 1:29.700, N/A
6, <@9000000000000000019>, JLT, +14.250, 1:29.800, N/A
7, <@9000000000000000015>, HTL, +17.300, 1:29.850, N/A
8, <@9000000000000000009>, ECH, +20.400, 1:29.900, N/A
9, <@9000000000000000013>, GLF, +23.500, 1:29.950, N/A
10, <@9000000000000000003>, BRV, +26.600, 1:30.000, N/A
11, <@9000000000000000021>, KLO, +29.700, 1:30.050, N/A
12, <@9000000000000000023>, ALP, +32.800, 1:30.100, N/A
13, <@9000000000000000012>, FOX, +35.900, 1:30.150, N/A
14, <@9000000000000000007>, DLT, +39.000, 1:30.200, N/A
15, <@9000000000000000017>, IND, +42.100, 1:30.250, N/A
16, <@9000000000000000006>, CHL, +45.200, 1:30.300, N/A
17, <@9000000000000000020>, JLT, +48.300, 1:30.350, N/A
18, <@9000000000000000016>, HTL, +51.400, 1:30.400, N/A
19, <@9000000000000000010>, ECH, +54.500, 1:30.450, N/A
20, <@9000000000000000014>, GLF, +1 Lap, 1:30.500, N/A
21, <@9000000000000000004>, BRV, DNF, N/A, N/A
22, <@9000000000000000022>, KLO, DNF, N/A, N/A""",
}

#: The answers to each round's check-in call, by the step that gives them.
ANSWERS = (
    (6, ("Division 1", 1), PASTES[6]), (8, ("Division 2", 1), PASTES[8]), (11, ("Division 1", 1), PASTES[11]),
    (33, ("Division 1", 2), PASTES[33]), (34, ("Division 2", 2), PASTES[34]),
    (36, ("Division 1", 2), "<@9000000000000000024>, accept"), (36, ("Division 2", 2), "<@9000000000000000045>, accept"),
    (63, ("Division 1", 3), PASTES[63]), (65, ("Division 2", 3), PASTES[65]),
    (66, ("Division 2", 3), "<@9000000000000000045>, accept"),
)

#: Who changed seats after the base was built: the step that did it, the driver, the division, and the team they went to,
#: or None for a driver who was left without a seat.
SEAT_CHANGES = (
    (3, "Kevin Keller", "Division 2", "BRV"), (44, "Pim Prasert", "Division 1", "Reserve"),
    (56, "Kai Kimura", "Division 2", None), (72, "Pim Prasert", "Division 1", None),
)

# ── The results ───────────────────────────────────────────────────────────

_D1, _D2 = "Division 1", "Division 2"

#: What each session of each round was entered with, by the number of the paste, and at which steps.
RACED = {
    (_D1, 1): {"Qualifying": ((17, 17),), "Race": ((18, 18),)},
    (_D2, 1): {"Qualifying": ((25, 25),), "Race": ((26, 26),)},
    (_D1, 2): {
        "Sprint Qualifying": ((38, 38),), "Sprint Race": ((39, 39),),
        "Feature Qualifying": ((40, 38),), "Feature Race": ((40, 39),),
    },
    # The last race was pasted wrong, and all four sessions entered again.
    (_D2, 2): {
        "Sprint Qualifying": ((51, 51),), "Sprint Race": ((52, 52),),
        "Feature Qualifying": ((53, 51),), "Feature Race": ((53, 53), (54, 52)),
    },
    (_D1, 3): {"Qualifying": ((68, 68),), "Race": ((69, 69),)},
    (_D2, 3): {"Qualifying": ((75, 75),), "Race": ((78, 78),)},
}
#: What an amendment put in place of a session's results, and from which step the league sees it.
AMENDED = {((_D1, 1), "Race"): ((86, 84),)}


@dataclass(frozen=True)
class Decided:
    """What was decided of a driver in a session, from the step it was approved at."""

    step: int
    of: tuple[str, int]
    session: str
    driver: str
    #: What was asked for, as it was typed, and what the picture's column shows of it.
    value: str
    column: str
    #: What a verdict says of it.
    says: str
    description: str
    justification: str
    #: The driver's time with it, or what stands in its place, where it changes that.
    time: str = ""
    on_appeal: bool = False


DECIDED = (
    Decided(20, (_D1, 1), "Race", "Rafael Rossi", "+5s", "+5s", "5 seconds added",
            "Gained an advantage leaving the track at Copse", "Track limits, lap 12", "+9.000"),
    Decided(21, (_D1, 1), "Race", "Rafael Rossi", "-2s", "-2s", "2 seconds removed",
            "Appeal upheld in part: only the last lap counted", "Onboard footage of laps 10 to 12", "+7.000", True),
    Decided(29, (_D2, 1), "Qualifying", "Lucas Lambert", "DSQ", "DSQ", "Disqualified",
            "Car below the minimum weight", "Technical delegate's report", "DSQ"),
    Decided(29, (_D2, 1), "Race", "Bastien Blanc", "+5s", "+5s", "5 seconds added",
            "Caused a collision at the first chicane", "Turn 1, lap 1", "+9.500"),
    Decided(29, (_D2, 1), "Race", "Diego Duarte", "-3s", "-3s", "3 seconds removed",
            "In-game penalty reduced on review", "The corner cut at turn 4 was forced", "+4.600"),
    Decided(29, (_D2, 1), "Race", "Noah Novak", "NFA", "—", "No further action",
            "Reported for impeding in the pit lane", "No infringement found on review"),
    Decided(29, (_D2, 1), "Race", "Kevin Keller", "+5s", "+5s", "5 seconds added",
            "Ignored blue flags", "Lap 20, sector 2", "+27.500"),
    Decided(44, (_D1, 2), "Sprint Race", "Bruno Bianchi", "+5s", "+5s", "5 seconds added",
            "Forced a driver off the track at turn 1", "Sprint race, lap 3", "+16.000"),
    Decided(46, (_D1, 2), "Sprint Race", "Bruno Bianchi", "-5s", "-5s", "5 seconds removed",
            "Appeal upheld: a racing incident", "Onboard footage from both cars", "+11.000", True),
)


# ── The attendance ────────────────────────────────────────────────────────

#: What each driver was charged for a round of a division, by the step its reports were approved at. Whoever is not
#: named was charged nothing.
CHARGED = (
    (20, _D1, {"Adam Archer": 3}),
    (29, _D2, {}),
    (44, _D1, {"Pim Prasert": 5, "Dirk Dekker": 4, "Ian Irwin": 3, "Victor Vance": 2}),
    (56, _D2, {"Kai Kimura": 3}),
    (70, _D1, {}),
    (79, _D2, {"Kevin Keller": 3}),
)
#: The attendance step 81 writes out, everybody else having none.
FINAL_ATTENDANCE = {
    _D1: {"Pim Prasert": 5, "Dirk Dekker": 4, "Adam Archer": 3, "Ian Irwin": 3, "Victor Vance": 2},
    _D2: {"Kai Kimura": 3, "Kevin Keller": 3},
}
#: The reserves who were placed into a seat, and so have a row on the sheet from then on.
PLACED = (
    (20, _D1, ("Willem Wouters",)), (29, _D2, ("Rory Reid", "Stefan Sommer")), (44, _D1, ("Xavier Xu",)),
)
#: The limit in force, by the step that set it, as the plate of a sheet has it.
LIMITS = ((2, "RESERVE AT", 5), (50, "SACKED AT", 3), (72, "SACKED AT", 5))
#: Who a sanction was carried out on, by the step, and what the sheets of the division say of it from then on.
SANCTIONS = (
    (44, "Pim Prasert", _D1, "Moved to Reserve"), (56, "Kai Kimura", _D2, "Sacked"), (72, "Pim Prasert", _D1, "Sacked"),
)


# ── The standings the spec writes out ─────────────────────────────────────

def _drivers(text: str) -> tuple[tuple[str, int], ...]:
    """The names and totals of *text*, `Kevin Keller 34, …`, a name without one having none."""
    found = []
    for each in " ".join(text.split()).split(", "):
        name, _space, points = each.rpartition(" ")
        found.append((name, int(points)) if points.isdigit() else (each, 0))
    return tuple(found)


def _teams(text: str) -> tuple[tuple[str, int], ...]:
    short = {
        "Alpha Racing": "ALP", "Bravo Motorsport": "BRV", "Charlie GP": "CHL", "Delta Racing": "DLT",
        "Echo Racing": "ECH", "Foxtrot Motorsport": "FOX", "Golf GP": "GLF", "Hotel Racing": "HTL",
        "India Motorsport": "IND", "Juliett GP": "JLT", "Kilo Racing": "KLO",
    }
    return tuple((short[name], points) for name, points in _drivers(text))


#: By the step that gives them, the division, the round they stand after and whether they are the teams'. Where the
#: spec leaves the rest to an earlier step or to "…", only those it names are here, from the first.
FROM_WITHIN = ((44, _D1, 2, True),)
STANDINGS = {
    (18, _D1, 1, False): _drivers("""Kevin Keller 34, Hiro Hayashi 30, Rafael Rossi 25, Emil Engel 21, Bruno Bianchi 18,
        Samuel Shaw 15, Olivier Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo Ulivi 5, Willem Wouters 4,
        Liam Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1, Felix Fournier, Tomas Torres, Pim Prasert, Jari Jokinen,
        Niels Nygaard, Dirk Dekker, Victor Vance, Adam Archer"""),
    (18, _D1, 1, True): _teams("""Foxtrot Motorsport 37, Delta Racing 32, India Motorsport 26, Alpha Racing 22,
        Charlie GP 21, Juliett GP 15, Hotel Racing 13, Echo Racing 11, Golf GP 9, Bravo Motorsport 7, Kilo Racing 5"""),
    (20, _D1, 1, False): _drivers("""Kevin Keller 34, Hiro Hayashi 30, Emil Engel 24, Rafael Rossi 22, Bruno Bianchi 18,
        Samuel Shaw 15, Olivier Orsini 13, Ian Irwin 11, Mateo Morales 9, Carlos Cortes 7, Ugo Ulivi 5, Willem Wouters 4,
        Liam Lavoie 3, Gabriel Gomes 2, Quinn Quayle 1, Felix Fournier, Tomas Torres, Pim Prasert, Jari Jokinen,
        Niels Nygaard, Dirk Dekker, Victor Vance, Adam Archer"""),
    (20, _D1, 1, True): _teams("""Foxtrot Motorsport 37, Delta Racing 32, Charlie GP 24, India Motorsport 23,
        Alpha Racing 22, Juliett GP 15, Hotel Racing 13, Echo Racing 11, Golf GP 9, Bravo Motorsport 7, Kilo Racing 5"""),
    (26, _D2, 1, False): _drivers("""Yuki Yamada 32, Finn Fischer 30, Aaron Abbott 26, Bastien Blanc 21, Lucas Lambert 19,
        Diego Duarte 15, Hugo Hartley 13, Jonas Janssen 11, Noah Novak 9, Pablo Pena 7, Zane Zeller 5, Conor Cole 4,
        Elias Eriksen 3, Gianni Galli 2, Isaac Ingram 1, Kevin Keller, Kai Kimura, Marco Moretti, Owen Oakley,
        Quentin Quint, Rory Reid, Stefan Sommer"""),
    (26, _D2, 1, True): _teams("""Alpha Racing 37, Foxtrot Motorsport 32, Charlie GP 26, Delta Racing 25,
        India Motorsport 19, Echo Racing 18, Golf GP 14, Hotel Racing 11, Juliett GP 9, Kilo Racing 7, Bravo Motorsport 0"""),
    (29, _D2, 1, False): _drivers("""Yuki Yamada 32, Finn Fischer 30, Aaron Abbott 27, Diego Duarte 21, Lucas Lambert 18,
        Hugo Hartley 15, Bastien Blanc 13, Jonas Janssen 11, Noah Novak 9, Pablo Pena 7, Zane Zeller 5, Conor Cole 4,
        Elias Eriksen 3, Gianni Galli 2, Isaac Ingram 1, Kai Kimura, Marco Moretti, Kevin Keller"""),
    (29, _D2, 1, True): _teams("""Alpha Racing 37, Foxtrot Motorsport 32, Charlie GP 27, Echo Racing 24,
        India Motorsport 18, Delta Racing 17, Golf GP 16, Hotel Racing 11, Juliett GP 9, Kilo Racing 7, Bravo Motorsport 0"""),
    (40, _D1, 2, False): _drivers("""Kevin Keller 80, Hiro Hayashi 72, Rafael Rossi 56, Emil Engel 52, Bruno Bianchi 42,
        Samuel Shaw 35"""),
    (40, _D1, 2, True): _teams("Foxtrot Motorsport 87, Delta Racing 77"),
    (44, _D1, 2, False): _drivers("""Kevin Keller 80, Hiro Hayashi 72, Rafael Rossi 56, Emil Engel 52, Bruno Bianchi 41,
        Samuel Shaw 36"""),
    (44, _D1, 2, True): _teams("Alpha Racing 50, Juliett GP 36"),
    (46, _D1, 2, False): _drivers("""Kevin Keller 80, Hiro Hayashi 72, Rafael Rossi 56, Emil Engel 52, Bruno Bianchi 42,
        Samuel Shaw 35"""),
    (54, _D2, 2, False): _drivers("Yuki Yamada 76, Finn Fischer 72, Aaron Abbott 61, Lucas Lambert 44"),
    (54, _D2, 2, True): _teams("Alpha Racing 86, Foxtrot Motorsport 76, Charlie GP 61"),
    (81, _D1, 3, False): _drivers("""Kevin Keller 114, Hiro Hayashi 102, Rafael Rossi 81, Emil Engel 73, Bruno Bianchi 60,
        Samuel Shaw 50, Olivier Orsini 43, Mateo Morales 32, Carlos Cortes 25, Ian Irwin 22, Ugo Ulivi 18, Liam Lavoie 10,
        Adam Archer 9, Gabriel Gomes 7, Willem Wouters 4, Quinn Quayle 3, Felix Fournier 2, Tomas Torres, Xavier Xu,
        Pim Prasert, Jari Jokinen, Niels Nygaard, Dirk Dekker, Victor Vance"""),
    (81, _D1, 3, True): _teams("""Foxtrot Motorsport 124, Delta Racing 109, India Motorsport 84, Charlie GP 75,
        Alpha Racing 73, Juliett GP 50, Hotel Racing 43, Golf GP 32, Bravo Motorsport 25, Echo Racing 22, Kilo Racing 18"""),
    (81, _D2, 3, False): _drivers("""Yuki Yamada 108, Finn Fischer 102, Aaron Abbott 85, Lucas Lambert 66, Bastien Blanc 59,
        Diego Duarte 56, Hugo Hartley 45, Jonas Janssen 36, Noah Novak 29, Pablo Pena 22, Zane Zeller 15, Conor Cole 12,
        Elias Eriksen 9, Gianni Galli 6, Isaac Ingram 3, Owen Oakley, Marco Moretti, Kai Kimura, Kevin Keller, Rory Reid,
        Stefan Sommer, Quentin Quint"""),
    (81, _D2, 3, True): _teams("""Alpha Racing 123, Foxtrot Motorsport 108, Charlie GP 85, Delta Racing 71,
        India Motorsport 66, Echo Racing 65, Golf GP 48, Hotel Racing 36, Juliett GP 29, Kilo Racing 22, Bravo Motorsport 0"""),
    (86, _D1, 1, False): _drivers("Hiro Hayashi 35, Kevin Keller 29, Emil Engel 24, Rafael Rossi 22"),
    (86, _D1, 1, True): _teams("Delta Racing 37, Foxtrot Motorsport 32"),
    (86, _D1, 3, False): _drivers("""Kevin Keller 109, Hiro Hayashi 107, Rafael Rossi 81, Emil Engel 73, Bruno Bianchi 60,
        Samuel Shaw 50, Olivier Orsini 43, Mateo Morales 32, Carlos Cortes 25, Ian Irwin 22, Ugo Ulivi 18, Liam Lavoie 10,
        Adam Archer 9, Gabriel Gomes 7, Willem Wouters 4, Quinn Quayle 3, Felix Fournier 2"""),
    (86, _D1, 3, True): _teams("""Foxtrot Motorsport 119, Delta Racing 114, India Motorsport 84, Charlie GP 75,
        Alpha Racing 73, Juliett GP 50, Hotel Racing 43, Golf GP 32, Bravo Motorsport 25, Echo Racing 22, Kilo Racing 18"""),
}

# ── What stands in the channels ───────────────────────────────────────────

@dataclass(frozen=True)
class Left:
    """What the spec leaves in a division's channels once a part of it is over."""

    #: The rounds whose results and standings are up.
    rounds: int
    #: The forecast that stands, by the end of its file's name, and how many messages the check-in has up.
    forecast: str = ""
    check_in: int = 0
    #: The banners (b) and the cards (c) that tell of decisions, each with the number of its round.
    verdicts: str = ""
    #: Whether the classification the season opened with is up above the rounds' standings, and its final one beneath.
    opening: bool = False
    final: bool = False


_D2_ROUND_1 = "1b 1c 1c 1c 1c 1c"
_D1_TWO_ROUNDS = "1b 1c 1b 1c 2b 2c 2c 2b 2c"
_D1_REBUILT = "2b 2c 3b 3c 1b 1c 1c 2b 2c 2c"

#: By the last step of each part, and division by division.
LEFT = {
    3: (Left(0, opening=True), Left(0, opening=True)),
    21: (Left(1, "round1_weather_p3", 3, "1b 1c 1b 1c", opening=True), Left(0, "round1_weather_p2", 2, opening=True)),
    31: (Left(1, verdicts="1b 1c 1b 1c", opening=True), Left(1, verdicts=_D2_ROUND_1, opening=True)),
    46: (
        Left(2, "round2_weather_p3_sprint", 3, _D1_TWO_ROUNDS, opening=True),
        Left(1, "round2_weather_p2_sprint", 2, _D2_ROUND_1, opening=True),
    ),
    61: (Left(2, verdicts=_D1_TWO_ROUNDS), Left(2, verdicts=f"{_D2_ROUND_1} 2b 2c")),
    71: (
        Left(3, "round3_weather_mystery", 3, _D1_TWO_ROUNDS), Left(2, "round3_weather_p2", 2, f"{_D2_ROUND_1} 2b 2c"),
    ),
    82: (Left(3, verdicts=f"{_D1_TWO_ROUNDS} 3b 3c"), Left(3, verdicts=f"{_D2_ROUND_1} 2b 2c")),
    86: (Left(3, verdicts=_D1_REBUILT), Left(3, verdicts=f"{_D2_ROUND_1} 2b 2c")),
    89: (Left(3, verdicts=_D1_REBUILT, final=True), Left(3, verdicts=f"{_D2_ROUND_1} 2b 2c", final=True)),
}
#: What `#bot-commands` has gained for everyone to see by the end of each part, by how each message opens.
ANNOUNCED = (
    (21, "✅ Round 1 (Division 1) is final"), (31, "✅ Round 1 (Division 2) is final"),
    (46, "✅ Round 2 (Division 1) is final"), (61, "✅ Round 2 (Division 2) is final"),
    (71, "✅ Round 3 (Division 1) is final"), (82, "✅ Round 3 (Division 2) is final"),
    (86, "✅ Round 1 (Division 1) is amended"),
)
