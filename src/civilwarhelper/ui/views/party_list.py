import discord


class PartyListView(discord.ui.View):
    PAGE_SIZE = 5

    def __init__(self, guild_id: int, party_rows: list[dict]):
        super().__init__(timeout=300)
        self.guild_id = guild_id
        self.party_rows = party_rows
        self.page = 0
        self.page_count = (len(party_rows) + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        self._update_buttons()

    def _update_buttons(self) -> None:
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page + 1 >= self.page_count

    def render(self) -> str:
        start = self.page * self.PAGE_SIZE
        lines = [
            f"**진행 중인 파티 · {len(self.party_rows)}개** "
            f"({self.page + 1}/{self.page_count} 페이지)"
        ]

        for party in self.party_rows[start : start + self.PAGE_SIZE]:
            game = "LoL" if party["game"] == "lol" else "발로란트"
            status = "모집 중" if party["status"] == "recruiting" else "출발"
            lines.append(
                f"\n**#{party['party_number']} · {game} · {status}**\n"
                f"파티장: <@{party['leader_user_id']}> · "
                f"현재 인원: **{party['active_count']}/5**"
            )

            channel_id = party["lobby_channel_id"]
            message_id = party["lobby_message_id"]
            if channel_id is not None and message_id is not None:
                lines.append(
                    f"[파티창 열기](https://discord.com/channels/"
                    f"{self.guild_id}/{channel_id}/{message_id})"
                )

        return "\n".join(lines)

    async def _turn_page(self, interaction: discord.Interaction, step: int) -> None:
        self.page = max(0, min(self.page_count - 1, self.page + step))
        self._update_buttons()
        await interaction.response.edit_message(
            content=self.render(),
            view=self,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    @discord.ui.button(label="이전", style=discord.ButtonStyle.secondary)
    async def previous_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._turn_page(interaction, -1)

    @discord.ui.button(label="다음", style=discord.ButtonStyle.secondary)
    async def next_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ) -> None:
        await self._turn_page(interaction, 1)
