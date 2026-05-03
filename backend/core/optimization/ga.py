"""Genetic Algorithm implementation for strategy parameter optimization."""

import random
from dataclasses import dataclass, field
from typing import Any, Callable, Optional
import numpy as np


@dataclass
class GAParams:
    """Parameters for a single individual in the GA population."""

    values: dict[str, float]
    fitness: float = 0.0

    def __hash__(self):
        return hash(tuple(sorted(self.values.items())))


@dataclass
class GAConfig:
    """Configuration for the Genetic Algorithm."""

    population_size: int = 50
    generations: int = 100
    elite_size: int = 5
    mutation_rate: float = 0.1
    crossover_rate: float = 0.7
    tournament_size: int = 3
    param_ranges: dict[str, tuple[float, float]] = field(default_factory=dict)
    objective: str = "sharpe"
    minimize: bool = False


class GeneticAlgorithm:
    """Genetic Algorithm for strategy parameter optimization."""

    def __init__(self, config: GAConfig, fitness_func: Callable[[dict[str, float]], float]):
        self.config = config
        self.fitness_func = fitness_func
        self.population: list[GAParams] = []
        self.best_individual: Optional[GAParams] = None
        self.history: list[float] = []

    def _initialize_population(self) -> list[GAParams]:
        """Initialize random population within parameter bounds."""
        population = []
        for _ in range(self.config.population_size):
            values = {}
            for param, (low, high) in self.config.param_ranges.items():
                values[param] = random.uniform(low, high)
            population.append(GAParams(values=values))
        return population

    def _evaluate_population(self) -> None:
        """Evaluate fitness for all individuals."""
        for individual in self.population:
            individual.fitness = self.fitness_func(individual.values)

    def _select_parent(self) -> GAParams:
        """Tournament selection for choosing parents."""
        tournament = random.sample(self.population, self.config.tournament_size)
        if self.config.minimize:
            return min(tournament, key=lambda x: x.fitness)
        return max(tournament, key=lambda x: x.fitness)

    def _crossover(self, parent1: GAParams, parent2: GAParams) -> GAParams:
        """Single-point crossover between two parents."""
        if random.random() > self.config.crossover_rate:
            return GAParams(values=parent1.values.copy())

        child_values = {}
        for param in parent1.values:
            if random.random() < 0.5:
                child_values[param] = parent1.values[param]
            else:
                child_values[param] = parent2.values[param]
        return GAParams(values=child_values)

    def _mutate(self, individual: GAParams) -> GAParams:
        """Gaussian mutation of individual parameters."""
        new_values = individual.values.copy()
        for param, (low, high) in self.config.param_ranges.items():
            if random.random() < self.config.mutation_rate:
                mutation = np.random.normal(0, (high - low) * 0.1)
                new_values[param] = np.clip(new_values[param] + mutation, low, high)
        return GAParams(values=new_values)

    def _elitism(self) -> list[GAParams]:
        """Select top elite individuals for next generation."""
        sorted_pop = sorted(
            self.population,
            key=lambda x: x.fitness,
            reverse=not self.config.minimize,
        )
        return sorted_pop[: self.config.elite_size]

    def run(self) -> GAParams:
        """Run the genetic algorithm optimization."""
        self.population = self._initialize_population()
        self._evaluate_population()

        for gen in range(self.config.generations):
            self._evaluate_population()

            current_best = max(
                self.population, key=lambda x: x.fitness
            ) if not self.config.minimize else min(self.population, key=lambda x: x.fitness)

            if self.best_individual is None or (
                not self.config.minimize and current_best.fitness > self.best_individual.fitness
            ) or (
                self.config.minimize and current_best.fitness < self.best_individual.fitness
            ):
                self.best_individual = GAParams(
                    values=current_best.values.copy(),
                    fitness=current_best.fitness,
                )

            self.history.append(current_best.fitness)

            new_population = self._elitism()

            while len(new_population) < self.config.population_size:
                parent1 = self._select_parent()
                parent2 = self._select_parent()
                child = self._crossover(parent1, parent2)
                child = self._mutate(child)
                new_population.append(child)

            self.population = new_population

        return self.best_individual

    def get_history(self) -> list[float]:
        """Return fitness history across generations."""
        return self.history