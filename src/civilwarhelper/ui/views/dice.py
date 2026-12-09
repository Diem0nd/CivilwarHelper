import asyncio
import logging
import random

import discord

from civilwarhelper.ui.emojis import get_custom_emoji


DICE_ROLLING_TEXTS = [
    ("🎲 **데구르르... 주사위가 백플립을 하는 것 같습니다...**", 24),
    ("🎲 **상대가 사기 주사위가 아니길 바라며, 손에 땀을 쥐고있습니다...**", 24),
    ("🎲 **주사위가 테이블 끝에서 아슬아슬하게 회전합니다...!**", 24),
    ("🎲 **기도하는 마음으로 주사위를 던졌습니다... 제발 이겨야 합니다!!**", 24),
    ("✨🌈 **[초희귀] 빛을 내는 말랑한 두부 위로 주사위가 슬로우 모션으로 굴러갑니다...!!** 🌈✨", 4),
]


class DiceGameView(discord.ui.View):
    def __init__(self, host_user: discord.abc.User):
        super().__init__(timeout=300)
        self.host_user = host_user
        self.red_user: discord.abc.User | None = None
        self.blue_user: discord.abc.User | None = None
        self.message: discord.Message | None = None
        self._lock = asyncio.Lock()

    def format_status_message(self) -> str:
        red_text = self.red_user.mention if self.red_user else "*대기 중...*"
        blue_text = self.blue_user.mention if self.blue_user else "*대기 중...*"

        return "\n".join([
            "🎲 **RED vs BLUE 주사위 대전**",
            f"🟥 **RED 진영**: {red_text}",
            f"🟦 **BLUE 진영**: {blue_text}",
            "",
            "👉 각 진영 대표가 버튼을 눌러 주세요. 두 명이 모이면 자동으로 시작합니다.",
            "이미 참가한 대표는 대전이 시작되기 전에 같은 버튼을 다시 눌러 나갈 수 있습니다.",
        ])

    @discord.ui.button(
        label="🟥 RED 진영 선택",
        style=discord.ButtonStyle.danger,
        custom_id="dice_select_red",
        row=0,
    )
    async def select_red(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._select_side(interaction, "RED")

    @discord.ui.button(
        label="🟦 BLUE 진영 선택",
        style=discord.ButtonStyle.primary,
        custom_id="dice_select_blue",
        row=0,
    )
    async def select_blue(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._select_side(interaction, "BLUE")

    async def _select_side(
        self, interaction: discord.Interaction, side: str
    ) -> None:
        async with self._lock:
            if self.is_finished():
                await interaction.response.send_message(
                    "이미 시작했거나 종료된 대전입니다.", ephemeral=True
                )
                return

            user = interaction.user
            current_user = self.red_user if side == "RED" else self.blue_user
            other_user = self.blue_user if side == "RED" else self.red_user

            if current_user is not None and current_user.id == user.id:
                selected_user = None
            elif other_user is not None and other_user.id == user.id:
                await interaction.response.send_message(
                    "한 사람이 두 진영에 동시에 참가할 수 없습니다.", ephemeral=True
                )
                return
            elif current_user is not None:
                await interaction.response.send_message(
                    f"이미 **{side}** 진영 대표가 참가했습니다.", ephemeral=True
                )
                return
            else:
                selected_user = user

            if side == "RED":
                self.red_user = selected_user
            else:
                self.blue_user = selected_user

            red_user = self.red_user
            blue_user = self.blue_user

            try:
                if red_user is None or blue_user is None:
                    await interaction.response.edit_message(
                        content=self.format_status_message(),
                        view=self,
                        allowed_mentions=discord.AllowedMentions.none(),
                    )
                    return

                texts, weights = zip(*DICE_ROLLING_TEXTS)
                rolling_text = random.choices(texts, weights=weights, k=1)[0]

                await interaction.response.edit_message(
                    content=(
                        f"🎲 **RED vs BLUE 주사위 대전**\n"
                        f"🟥 {red_user.mention} vs 🟦 {blue_user.mention}\n\n"
                        f"{rolling_text}"
                    ),
                    view=None,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException:
                # 화면 갱신에 실패하면 버튼을 누르기 전의 참가 상태로 복원합니다.
                if side == "RED":
                    self.red_user = current_user
                else:
                    self.blue_user = current_user
                raise

            # 두 대표가 확정됐으므로 추가 참가나 취소를 받지 않습니다.
            self.stop()

        await asyncio.sleep(1.6)

        red_roll = random.randint(1, 6)
        blue_roll = random.randint(1, 6)
        red_emoji = get_custom_emoji(f"Dice{red_roll}", f"🎲({red_roll})")
        blue_emoji = get_custom_emoji(f"Dice{blue_roll}", f"🎲({blue_roll})")

        if red_roll > blue_roll:
            result = f"{get_custom_emoji('AWin', '✅')} **🟥 RED 진영 승리!**"
        elif blue_roll > red_roll:
            result = f"{get_custom_emoji('AWin', '✅')} **🟦 BLUE 진영 승리!**"
        else:
            result = "🤝 **무승부!**"

        await interaction.edit_original_response(
            content="\n".join([
                "🎲 **주사위 대전 결과**",
                "",
                f"🟥 **RED** ({red_user.mention}): {red_emoji} **{red_roll}**",
                f"🟦 **BLUE** ({blue_user.mention}): {blue_emoji} **{blue_roll}**",
                "",
                result,
            ]),
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @discord.ui.button(
        label="✖️ 취소",
        style=discord.ButtonStyle.secondary,
        custom_id="dice_cancel",
        row=0,
    )
    async def cancel(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        async with self._lock:
            if self.is_finished():
                await interaction.response.send_message(
                    "이미 시작했거나 종료된 대전입니다.", ephemeral=True
                )
                return

            allowed_ids = {self.host_user.id}
            if self.red_user is not None:
                allowed_ids.add(self.red_user.id)
            if self.blue_user is not None:
                allowed_ids.add(self.blue_user.id)

            if interaction.user.id not in allowed_ids:
                await interaction.response.send_message(
                    "대전 생성자 또는 참가자만 취소할 수 있습니다.", ephemeral=True
                )
                return

            await interaction.response.edit_message(
                content="🛑 주사위 대전이 취소되었습니다.",
                view=None,
                allowed_mentions=discord.AllowedMentions.none(),
            )
            self.stop()

    async def on_timeout(self) -> None:
        async with self._lock:
            if self.message is None:
                return
            if self.red_user is not None and self.blue_user is not None:
                return

            try:
                await self.message.edit(
                    content="⌛ 참가 대기 시간이 지나 주사위 대전이 종료되었습니다.",
                    view=None,
                    allowed_mentions=discord.AllowedMentions.none(),
                )
            except discord.HTTPException as error:
                logging.debug("주사위 대전 만료 메시지 갱신 실패: %s", error)