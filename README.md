To open the device you just unscrew the two screws from the bottom with a Philips screwdriver and carefully pry the top off with a spudger or a thin piece of metal. I ended up using the can opener of a swiss army knife which broke the top a little bit so be careful.

<img width="1113" height="626" alt="image" src="https://github.com/user-attachments/assets/61010930-7762-4189-b94c-61c2bc945116" />

First i disconnected the wifi antenas which it turns out was not really necessary because the serial port is located to the top-right of the board next to the usb and there is no need to flip it around.
<img width="1125" height="2000" alt="image" src="https://github.com/user-attachments/assets/fe8a7ee4-657d-449b-9450-1e773765ffbe" />
Normally you need some usb to serial adapter but i have none so i used an rp2040 board i have lying around and just lodged jumpers in the holes using tinfoil because i didnt want to use a soldering iron near delicate components, i'm not skilled enough and i have knocked resistors off boards before.
Initially it kinda worked but eventually i started picking up noise in PuTTY when i pasted so i had claude make a python script to slowly paste and confirm it received the output back. Speaking of claude it did not like my framing of the whole endeavor as "reverse engineering" and downgraded me to opus 4.8 .

<img width="1780" height="658" alt="image" src="https://github.com/user-attachments/assets/af857e71-a064-40db-8299-295ed8fac3ed" />
<h4>(Imagine my surprise when opus 4.8 later found that TP-Link actually uses an ancient openwrt from 2012 that they somehow butchered to not have working ssh)</h4>
<img width="508" height="202" alt="image" src="https://github.com/user-attachments/assets/47463cb7-82b5-4834-b153-dba5cfae57d2" />
<br>
It still did a good job but its slow and because i had opened my router i had to use mobile data for internet so it was even slower. Also it had me paste commands myself before i explicitly told it to do it on its own.

Anyway the first thing to do is to get to the cfe there is a 1 second window to spam enter to get there once you see an led turn red youre in an AI agent can take over from there.

I had claude compile a [rooting guide](https://github.com/raytopoulos/My-TP-Link-Archer-AX20-v1-rooting-journey/blob/main/ROOTING.md) and an md documenting the [device's quirks](https://github.com/raytopoulos/My-TP-Link-Archer-AX20-v1-rooting-journey/blob/main/DEVICE-NOTES.md).
