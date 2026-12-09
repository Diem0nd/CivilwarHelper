import discord

from civilwarhelper.db.mentions import set_recruitment_mention_role_id

class RecruitmentMentionSettingsView(discord.ui.View):
    def __init__(
        self,
        guild_id: int,
        requester_id: int,
        game: str,
        game_label: str,
    ):
        super().__init__(timeout=180)
        self.guild_id = guild_id
        self.requester_id = requester_id
        self.game = game
        self.game_label = game_label

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.guild_id != self.guild_id
            or interaction.user.id != self.requester_id
            or not interaction.permissions.manage_guild
        ):
            await interaction.response.send_message(
                "이 설정은 명령어를 실행한 서버 관리자만 변경할 수 있습니다.",
                ephemeral=True,
            )
            return False
        return True

    @discord.ui.select(
        cls=discord.ui.RoleSelect,
        placeholder="모집할 때 멘션할 역할을 선택하세요",
        min_values=1,
        max_values=1,
    )
    async def select_role(
        self,
        interaction: discord.Interaction,
        select: discord.ui.RoleSelect,
    ) -> None:
        role = select.values[0]

        if role.is_default():
            await interaction.response.send_message(
                "기본 멘션을 사용하려면 `@everyone으로 되돌리기` 버튼을 눌러주세요.",
                ephemeral=True,
            )
            return

        set_recruitment_mention_role_id(self.guild_id, self.game, role.id)
        await interaction.response.edit_message(
            content=f"**{self.game_label}**의 다음 모집부터 {role.mention} 역할을 멘션합니다.",
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.stop()

    @discord.ui.button(
        label="@everyone으로 되돌리기",
        style=discord.ButtonStyle.secondary,
    )
    async def reset_to_everyone(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        set_recruitment_mention_role_id(self.guild_id, self.game, None)
        await interaction.response.edit_message(
            content=f"**{self.game_label}**의 다음 모집부터 `@everyone`을 사용합니다.",
            view=None,
            allowed_mentions=discord.AllowedMentions.none(),
        )
        self.stop()