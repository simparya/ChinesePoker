"""Smoothed mixture inference from permitted coarse row observations."""
import numpy as np
from game.hand_ranking import BASE, rank
from game.layout import enumerate_layouts
from game.deck import deal
from .opponent_simulator import arrange, bounded_count, validate_mixture
from .monte_carlo_optimizer import validate_ranks
from .tradeoff_evaluator import recipe_index


class OpponentProfiler:
    def __init__(self, prior, smoothing=20., forgetting=1.):
        names, weights = validate_mixture(prior)
        if (any(isinstance(v, bool) or not isinstance(v, (float, int)) or not 0 < v <= np.finfo(float).max
                for v in (smoothing, forgetting)) or forgetting > 1):
            raise ValueError('Invalid smoothing or forgetting')
        self.names = names
        with np.errstate(over='ignore', under='ignore'):
            self.prior = weights * float(smoothing)
            total = self.prior.sum()
        if not np.isfinite(total) or total <= 0 or np.any((weights > 0) & (self.prior == 0)):
            raise ValueError('Smoothing cannot preserve the opponent mixture')
        self.counts = self.prior.copy()
        self.forgetting = forgetting
        self.histograms = None
        self.joint_histograms = None
        self.observations = 0
        self.front_counts = np.ones(4)
        self.middle_counts = np.ones(10)
        self.back_counts = np.ones(10)
        self.concentration = []

    def calibrate(self, rules, seed=701, hands=12, *, joint_prior_strength=None, check_time=None):
        """Fit the marginal model and, optionally, a joint model shrunk toward it."""
        if joint_prior_strength is not None and not (np.isfinite(joint_prior_strength) and joint_prior_strength > 0):
            raise ValueError('Joint prior strength must be finite and positive')
        hands = bounded_count(hands, 'Calibration hands', 0)
        rng = np.random.default_rng(seed)
        hist = np.ones((len(self.names),3,10))
        triples = np.zeros((len(self.names), 10, 10, 10)) if joint_prior_strength is not None else None
        for _ in range(hands):
            if check_time is not None:
                check_time()
            hand = deal(rng)[0]
            for k, policy in enumerate(self.names):
                rows = arrange(hand, policy, rules, rng)
                categories = tuple(rank(row, rules) // BASE for row in rows)
                for j, category in enumerate(categories):
                    hist[k, j, category] += 1
                if triples is not None:
                    triples[(k, *categories)] += 1
        histograms = hist / hist.sum(axis=2, keepdims=True)
        joint_histograms = None
        if triples is not None:
            front, middle, back = histograms.transpose(1, 0, 2)
            prior = front[:, :, None, None] * middle[:, None, :, None] * back[:, None, None, :]
            total = max(hands, 0) + joint_prior_strength
            joint_histograms = triples / total + (joint_prior_strength / total) * prior
            if np.any(joint_histograms <= 0):
                raise ValueError('Joint prior strength is too small to retain positive probabilities')
        self.histograms = histograms
        self.joint_histograms = joint_histograms

    def category_likelihood(self, categories, *, use_joint=True):
        """Return likelihoods for a front, middle and back category without updating the profile."""
        if self.histograms is None:
            raise ValueError('Calibrate on independent hands before observing summaries')
        categories = np.asarray(categories)
        if (categories.shape != (3,) or not np.issubdtype(categories.dtype, np.integer)
                or np.any((categories < 0) | (categories >= self.histograms.shape[-1]))):
            raise ValueError('Expected three valid row categories')
        if use_joint and self.joint_histograms is not None:
            return self.joint_histograms[(slice(None), *categories)].copy()
        return np.prod(self.histograms[:, np.arange(3), categories], axis=1)

    def mixture(self):
        return dict(zip(self.names, (self.counts/self.counts.sum()).tolist()))

    def observe(self, strengths, rules, *, full_hand=None):
        if (not isinstance(strengths, (tuple, list, np.ndarray)) or np.ma.isMaskedArray(strengths)
                or np.shape(strengths) != (3,) or any(isinstance(v, (bool, np.bool_)) for v in strengths)):
            raise ValueError('Only permitted front/middle/back strength observations accepted')
        strengths = validate_ranks(np.asarray(strengths), rules)
        cats = strengths//BASE
        if full_hand is not None:
            layouts = enumerate_layouts(full_hand, rules)
            likelihood = []
            for name in self.names:
                if name in ('random','mc'):
                    likelihood.append(.1)
                else:
                    predicted = layouts.strengths[recipe_index(layouts,name)]
                    likelihood.append(float(np.exp(-np.abs(predicted-strengths).sum()/BASE)))
            likelihood = np.array(likelihood)
        else:
            likelihood = self.category_likelihood(cats)
        if full_hand is None and self.joint_histograms is not None:
            active = self.counts > 0
            log_posterior = np.log(self.counts[active]) + np.log(likelihood[active])
            posterior = np.zeros_like(self.counts)
            posterior[active] = np.exp(log_posterior - log_posterior.max())
        else:
            posterior = (self.counts/self.counts.sum())*likelihood
        posterior /= posterior.sum()
        self.counts = self.prior + (self.counts-self.prior)*self.forgetting + posterior
        self.observations += 1
        self.front_counts[cats[0]] += 1
        self.middle_counts[cats[1]] += 1
        self.back_counts[cats[2]] += 1
        self.concentration.append(float(np.std(strengths/BASE/np.array([4,9,9]))))
        return self.mixture()
