"""Behavior tests for dataset-builder module commands."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import pytest

from airline_research.dataset_builder import final_pipeline as final_command
from airline_research.dataset_builder import flights_pipeline as flight_command
from airline_research.dataset_builder import identify_exits as exit_command
from airline_research.dataset_builder.commands.domain import (
    ExitMatchOptions,
    FinalBuildOptions,
    FlightBuildOptions,
)
from airline_research.dataset_builder.commands.use_cases import (
    ExitMatchDependencies,
    FinalBuildDependencies,
    FlightBuildDependencies,
    run_exit_match,
    run_final_build,
    run_flight_build,
)
from airline_research.dataset_builder.identify_exits import read_flights_workbook


def build_example_flights(raw_data_dir: str | Path) -> pd.DataFrame:
    return pd.DataFrame({"raw_data_dir": [str(raw_data_dir)]})


def build_example_final_panel(
    output_path: str | Path,
    diagnostics_dir: str | Path,
) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "output_path": [str(output_path)],
            "diagnostics_dir": [str(diagnostics_dir)],
        }
    )


def match_example_exits(flights: pd.DataFrame) -> pd.DataFrame:
    return flights.assign(affected=1)


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandPaths:
    raw: Path
    score: Path
    input: Path
    output: Path
    diagnostics: Path


class TestDatasetCommands:
    @pytest.fixture
    def input_flights(self) -> pd.DataFrame:
        return pd.DataFrame({"carrier": ["F9"], "year": [2022]})

    @pytest.fixture
    def command_paths(self, tmp_path: Path) -> CommandPaths:
        raw = tmp_path / "source" / "raw"
        raw.mkdir(parents=True)
        score = tmp_path / "scores.csv"
        score.write_text("carrier,spectrum_score,spectrum_side\n")
        input_path = tmp_path / "input.xlsx"
        pd.DataFrame(
            {"route": ["AAA-BBB"], "carrier": ["F9"], "year": [2022], "quarter": [2]}
        ).to_excel(input_path, index=False)
        return CommandPaths(
            raw=raw,
            score=score,
            input=input_path,
            output=tmp_path / "nested" / "output.xlsx",
            diagnostics=tmp_path / "diagnostics",
        )

    def test_flight_command_creates_output_parent(self, tmp_path: Path) -> None:
        options = FlightBuildOptions(
            raw_data_dir=tmp_path / "raw",
            output_path=tmp_path / "nested" / "flights.xlsx",
        )

        flights = run_flight_build(
            options,
            FlightBuildDependencies(build=build_example_flights),
        )

        assert flights.loc[0, "raw_data_dir"] == str(options.raw_data_dir)
        pd.testing.assert_frame_equal(pd.read_excel(options.output_path), flights)

    def test_final_command_passes_both_destinations(self, tmp_path: Path) -> None:
        options = FinalBuildOptions(
            output_path=tmp_path / "final.xlsx",
            diagnostics_dir=tmp_path / "diagnostics",
        )

        panel = run_final_build(
            options,
            FinalBuildDependencies(build=build_example_final_panel),
        )

        assert panel.loc[0].to_dict() == {
            "output_path": str(options.output_path),
            "diagnostics_dir": str(options.diagnostics_dir),
        }

    def test_exit_command_reads_matches_and_writes(
        self,
        tmp_path: Path,
        input_flights: pd.DataFrame,
    ) -> None:
        options = ExitMatchOptions(
            input_path=tmp_path / "flights.xlsx",
            output_path=tmp_path / "nested" / "flights_with_exits.xlsx",
        )
        input_flights.to_excel(options.input_path, index=False)

        matched = run_exit_match(
            options,
            ExitMatchDependencies(
                read_workbook=read_flights_workbook,
                match=match_example_exits,
            ),
        )

        assert matched["affected"].tolist() == [1]
        pd.testing.assert_frame_equal(pd.read_excel(options.output_path), matched)

    def test_flight_main_uses_explicit_paths(
        self, command_paths: CommandPaths, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(flight_command, "flight_pipeline", build_example_flights)

        code = flight_command.main(
            [
                "--raw-data-dir",
                str(command_paths.raw),
                "--output-path",
                str(command_paths.output),
            ]
        )

        assert code == 0
        assert pd.read_excel(command_paths.output).loc[0, "raw_data_dir"] == str(
            command_paths.raw
        )

    def test_exit_main_uses_explicit_paths(
        self, command_paths: CommandPaths, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def exits_from_raw(
            raw_data_dir: Path, *, download: bool = False
        ) -> pd.DataFrame:
            assert raw_data_dir == command_paths.raw
            assert download is False
            return pd.DataFrame(
                {
                    "route": ["AAA-BBB"],
                    "carrier": ["F9"],
                    "exit_start_month": ["2022-04"],
                    "return_month": [None],
                }
            )

        monkeypatch.setattr(exit_command, "exits_pipeline_with_raw", exits_from_raw)

        code = exit_command.main(
            [
                "--raw-data-dir",
                str(command_paths.raw),
                "--input-path",
                str(command_paths.input),
                "--output-path",
                str(command_paths.output),
            ]
        )

        assert code == 0
        assert pd.read_excel(command_paths.output)["affected"].tolist() == [1]

    def test_final_main_uses_explicit_paths(
        self, command_paths: CommandPaths, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def build_final(options: FinalBuildOptions) -> pd.DataFrame:
            frame = pd.DataFrame(
                {
                    "raw": [str(options.raw_data_dir)],
                    "score": [str(options.score_path)],
                    "diagnostics": [str(options.diagnostics_dir)],
                }
            )
            options.output_path.parent.mkdir(parents=True, exist_ok=True)
            frame.to_excel(options.output_path, index=False)
            return frame

        monkeypatch.setattr(final_command, "final_pipeline_with_options", build_final)

        code = final_command.main(
            [
                "--raw-data-dir",
                str(command_paths.raw),
                "--score-path",
                str(command_paths.score),
                "--output-path",
                str(command_paths.output),
                "--diagnostics-dir",
                str(command_paths.diagnostics),
            ]
        )

        assert code == 0
        assert pd.read_excel(command_paths.output).loc[0].to_dict() == {
            "raw": str(command_paths.raw),
            "score": str(command_paths.score),
            "diagnostics": str(command_paths.diagnostics),
        }

    @pytest.mark.parametrize(
        "main",
        [
            pytest.param(flight_command.main, id="flights"),
            pytest.param(exit_command.main, id="exits"),
            pytest.param(final_command.main, id="final"),
        ],
    )
    def test_help_exits_without_running_build(
        self,
        main: Callable[[Sequence[str] | None], int],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as result:
            main(["--help"])

        assert result.value.code == 0
        assert "--output-path" in capsys.readouterr().out

    @pytest.mark.parametrize(
        "main",
        [
            pytest.param(flight_command.main, id="flights"),
            pytest.param(exit_command.main, id="exits"),
            pytest.param(final_command.main, id="final"),
        ],
    )
    def test_unknown_option_is_rejected(
        self,
        main: Callable[[Sequence[str] | None], int],
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        with pytest.raises(SystemExit) as result:
            main(["--unexpected"])

        assert result.value.code == 2
        assert "unrecognized arguments: --unexpected" in capsys.readouterr().err
