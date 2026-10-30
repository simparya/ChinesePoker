from game.layout import enumerate_layouts


class ExhaustiveSearcher:
    def __init__(self, rules):
        self.rules = rules

    def search(self, hand):
        return enumerate_layouts(hand, self.rules)
